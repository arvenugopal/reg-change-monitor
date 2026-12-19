"""FastAPI backend for MAS & BNM Regulatory Change Monitor."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException

from rcm.actions.digest import generate_weekly_digest
from rcm.actions.jira_mock import JiraMockClient
from rcm.agents.workflow import RegChangeAgent
from rcm.collector.crawler import RegCrawler
from rcm.config import load_app_config, load_env_settings
from rcm.llm.gateway import ModelGateway
from rcm.models import ApprovalRequest
from rcm.rag.embeddings import BedrockTitanEmbedder, Embedder, LocalHashEmbedder
from rcm.rag.ingest import load_policy_directory
from rcm.rag.store import LocalVectorStore, PgVectorStore, VectorStore
from rcm.storage.audit import AuditLogger
from rcm.storage.db import DatabaseStore


def create_app(
    *,
    database_url: str | None = None,
    vector_backend: str | None = None,
    llm_mode: str | None = None,
    cache_dir: Path | None = None,
    outbox_dir: Path | None = None,
) -> FastAPI:
    cfg = load_app_config()
    env = load_env_settings()
    root = cfg.repo_root

    db_url = database_url or env.database_url
    backend = vector_backend or env.vector_backend
    mode = llm_mode or env.llm_mode or cfg.llm.default_mode
    c_dir = Path(cache_dir or env.cache_dir)
    o_dir = Path(outbox_dir or env.outbox_dir)

    region = env.bedrock_region or cfg.llm.bedrock_region
    embedder: Embedder = (
        BedrockTitanEmbedder(region=region, dim=cfg.rag.embedding_dim)
        if mode == "bedrock" and backend == "pgvector"
        else LocalHashEmbedder(dim=cfg.rag.embedding_dim)
    )
    store: VectorStore = (
        PgVectorStore(db_url, embedder=embedder, dim=cfg.rag.embedding_dim)
        if backend == "pgvector"
        else LocalVectorStore(embedder=embedder)
    )
    if store.count() == 0:
        store.upsert(load_policy_directory(root / "data" / "internal_policies", embedder))

    db = DatabaseStore(db_url)
    audit = AuditLogger(db)
    jira = JiraMockClient(db, project_key=cfg.jira_mock.project_key)
    gateway = ModelGateway(
        mode=mode,
        bedrock_region=region,
        bedrock_model_id=env.bedrock_model_id or cfg.llm.bedrock_model_id,
        bedrock_guardrail_id=env.bedrock_guardrail_id or cfg.llm.bedrock_guardrail_id,
        bedrock_guardrail_version=env.bedrock_guardrail_version or cfg.llm.bedrock_guardrail_version,
    )
    crawler = RegCrawler(cfg.crawler, cache_dir=c_dir, snapshots_dir=root / "data" / "reg_snapshots")
    agent = RegChangeAgent(config=cfg, store=store, gateway=gateway, db=db, jira=jira, audit=audit)

    app = FastAPI(
        title="MAS & BNM Regulatory Change Monitor API",
        version="0.1.0",
        description="Reference build using public MAS/BNM snapshots and synthetic internal policies.",
    )
    app.state.db = db
    app.state.audit = audit
    app.state.store = store
    app.state.crawler = crawler
    app.state.agent = agent
    app.state.jira = jira

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "llm_mode": mode,
            "vector_backend": backend,
            "indexed_policy_clauses": store.count(),
        }

    @app.post("/crawl/snapshots/{stage}")
    def crawl_stage(stage: Literal["v1", "v2"]) -> dict[str, Any]:
        docs = crawler.collect_snapshots(stage=stage)
        detected: list[dict[str, Any]] = []
        unchanged = 0
        for doc in docs:
            change = agent.process_document(doc)
            if change is None:
                unchanged += 1
            else:
                detected.append(change.model_dump(mode="json"))
        return {
            "stage": stage,
            "fetched": len(docs),
            "detected_changes": len(detected),
            "unchanged": unchanged,
            "changes": detected,
        }

    @app.get("/changes")
    def list_changes(status: str | None = None, impact: str | None = None) -> dict[str, Any]:
        items = db.list_changes(status=status, impact=impact)
        return {"count": len(items), "changes": [c.model_dump(mode="json") for c in items]}

    @app.post("/changes/{change_id}/decision")
    def decide_change(change_id: str, req: ApprovalRequest) -> dict[str, Any]:
        change = db.get_change(change_id)
        if change is None:
            raise HTTPException(status_code=404, detail="Change not found")
        if change.status != "awaiting_approval":
            raise HTTPException(status_code=409, detail=f"Change is not awaiting approval (status={change.status})")

        now = datetime.now(UTC)
        if req.action == "approve":
            ticket = jira.create_ticket(change, approved_by=req.officer)
            updated = change.model_copy(
                update={
                    "status": "approved_ticketed",
                    "ticket_id": ticket.ticket_id,
                    "approved_by": req.officer,
                    "approval_comment": req.comment,
                    "updated_at": now,
                }
            )
            db.save_change(updated)
            audit.append(
                event_type="approval_and_ticket",
                doc_id=updated.doc_id,
                change_id=updated.change_id,
                sources_used=[f"{updated.doc_id}@{updated.version}"],
                model_id=updated.model_id,
                guardrail_status=updated.guardrail_status,
                actor=req.officer,
                payload_summary=f"Approved high-impact change and dispatched Jira mock {ticket.ticket_id}",
            )
            return {"change": updated.model_dump(mode="json"), "ticket": ticket.model_dump(mode="json")}

        updated = change.model_copy(
            update={
                "status": "rejected",
                "approved_by": req.officer,
                "approval_comment": req.comment,
                "updated_at": now,
            }
        )
        db.save_change(updated)
        audit.append(
            event_type="rejection",
            doc_id=updated.doc_id,
            change_id=updated.change_id,
            sources_used=[f"{updated.doc_id}@{updated.version}"],
            model_id=updated.model_id,
            guardrail_status=updated.guardrail_status,
            actor=req.officer,
            payload_summary=f"Rejected high-impact change without ticket dispatch: {req.comment}",
        )
        return {"change": updated.model_dump(mode="json"), "ticket": None}

    @app.get("/tickets")
    def list_tickets() -> dict[str, Any]:
        tickets = db.list_tickets()
        return {"count": len(tickets), "tickets": [t.model_dump(mode="json") for t in tickets]}

    @app.post("/digest/send")
    def send_digest() -> dict[str, Any]:
        changes = db.list_changes()
        digest = generate_weekly_digest(
            db=db,
            changes=changes,
            recipients=cfg.digest.recipients,
            outbox_dir=o_dir,
        )
        audit.append(
            event_type="digest_sent",
            doc_id="ALL",
            change_id=digest.digest_id,
            sources_used=[c.doc_id for c in changes[:10]],
            model_id="digest-generator",
            guardrail_status="passed",
            actor="rcm-scheduler",
            payload_summary=digest.subject,
        )
        return digest.model_dump(mode="json")

    @app.get("/digests")
    def list_digests() -> dict[str, Any]:
        digests = db.list_digests()
        return {"count": len(digests), "digests": [d.model_dump(mode="json") for d in digests]}

    @app.get("/audit")
    def get_audit() -> dict[str, Any]:
        entries = audit.list_entries()
        return {"count": len(entries), "entries": [e.model_dump(mode="json") for e in entries]}

    @app.get("/audit/verify")
    def verify_audit() -> dict[str, Any]:
        return audit.verify_chain()

    return app


app = create_app()
