"""CLI entry point for Regulatory Change Monitor (rcm)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rcm.actions.digest import generate_weekly_digest
from rcm.actions.jira_mock import JiraMockClient
from rcm.agents.workflow import RegChangeAgent
from rcm.collector.crawler import RegCrawler
from rcm.config import load_app_config
from rcm.eval.runner import run_eval
from rcm.llm.gateway import ModelGateway
from rcm.rag.embeddings import LocalHashEmbedder
from rcm.rag.ingest import load_policy_directory
from rcm.rag.store import LocalVectorStore
from rcm.storage.audit import AuditLogger
from rcm.storage.db import DatabaseStore


def _cmd_eval(args: argparse.Namespace) -> int:
    report = run_eval(llm_mode=args.llm_mode)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


def _cmd_demo(args: argparse.Namespace) -> int:
    cfg = load_app_config()
    root = cfg.repo_root
    embedder = LocalHashEmbedder(dim=cfg.rag.embedding_dim)
    store = LocalVectorStore(embedder=embedder)
    store.upsert(load_policy_directory(root / "data" / "internal_policies", embedder))

    db = DatabaseStore(args.db)
    audit = AuditLogger(db)
    jira = JiraMockClient(db, project_key=cfg.jira_mock.project_key)
    crawler = RegCrawler(cfg.crawler, cache_dir=Path(args.cache_dir), snapshots_dir=root / "data" / "reg_snapshots")
    agent = RegChangeAgent(
        config=cfg,
        store=store,
        gateway=ModelGateway(mode=args.llm_mode),
        db=db,
        jira=jira,
        audit=audit,
    )

    v1_docs = crawler.collect_snapshots(stage="v1")
    for doc in v1_docs:
        agent.process_document(doc)
    v2_docs = crawler.collect_snapshots(stage="v2")
    v2_changes = [c for d in v2_docs if (c := agent.process_document(d)) is not None]
    digest = generate_weekly_digest(
        db=db,
        changes=db.list_changes(),
        recipients=cfg.digest.recipients,
        outbox_dir=Path(args.outbox_dir),
    )
    print(
        json.dumps(
            {
                "v1_fetched": len(v1_docs),
                "v2_fetched": len(v2_docs),
                "v2_detected_changes": len(v2_changes),
                "awaiting_approval": sum(1 for c in db.list_changes() if c.status == "awaiting_approval"),
                "tickets_created": len(db.list_tickets()),
                "digest_id": digest.digest_id,
                "audit_valid": audit.verify_chain()["valid"],
            },
            indent=2,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="rcm", description="MAS & BNM Regulatory Change Monitor CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_eval = sub.add_parser("eval", help="Run the 30-case MAS/BNM evaluation CI gate")
    p_eval.add_argument("--llm-mode", default="mock", choices=["mock", "bedrock"])
    p_eval.set_defaults(func=_cmd_eval)

    p_demo = sub.add_parser("demo", help="Run baseline v1 -> update v2 snapshot pipeline and weekly digest")
    p_demo.add_argument("--llm-mode", default="mock", choices=["mock", "bedrock"])
    p_demo.add_argument("--db", default="sqlite:///./rcm_local.db")
    p_demo.add_argument("--cache-dir", default="./cache")
    p_demo.add_argument("--outbox-dir", default="./outbox")
    p_demo.set_defaults(func=_cmd_demo)

    args = parser.parse_args(argv)
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main(sys.argv[1:])
