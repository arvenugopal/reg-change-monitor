"""LangGraph state graph: detect -> guard -> understand -> map -> impact -> act/queue -> audit."""

from __future__ import annotations

from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, StateGraph

from rcm.actions.jira_mock import JiraMockClient
from rcm.collector.extractor import extract_dates
from rcm.config import AppConfig
from rcm.diff.clause_diff import compute_clause_diff
from rcm.llm.gateway import ModelGateway, classify_tags, rate_impact
from rcm.models import (
    ChangeKind,
    ChangeStatus,
    ClauseDiff,
    ImpactLevel,
    PolicyMapping,
    RegChange,
    RegDocument,
)
from rcm.rag.store import VectorStore
from rcm.storage.audit import AuditLogger
from rcm.storage.db import DatabaseStore


class RCState(TypedDict, total=False):
    old_doc: RegDocument | None
    new_doc: RegDocument
    change_kind: ChangeKind
    clause_diffs: list[ClauseDiff]
    sanitized_text: str
    guardrail_blocked: bool
    guardrail_status: str
    tags: list[str]
    effective_date: str | None
    consultation_deadline: str | None
    summary: str
    model_id: str
    mappings: list[PolicyMapping]
    primary_owner: str
    impact: ImpactLevel
    status: ChangeStatus
    ticket_id: str | None
    change: RegChange | None


class RegChangeAgent:
    """Orchestrates MAS/BNM change detection, policy mapping, impact rating, and Jira approval gating."""

    def __init__(
        self,
        *,
        config: AppConfig,
        store: VectorStore,
        gateway: ModelGateway,
        db: DatabaseStore | None = None,
        jira: JiraMockClient | None = None,
        audit: AuditLogger | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.gateway = gateway
        self.db = db
        self.jira = jira
        self.audit = audit
        self.graph = self._build_graph()

    def _build_graph(self):
        b = StateGraph(RCState)
        b.add_node("detect", self._node_detect)
        b.add_node("guard", self._node_guard)
        b.add_node("understand", self._node_understand)
        b.add_node("map_policies", self._node_map_policies)
        b.add_node("act_and_audit", self._node_act_and_audit)

        b.set_entry_point("detect")
        b.add_edge("detect", "guard")
        b.add_edge("guard", "understand")
        b.add_edge("understand", "map_policies")
        b.add_edge("map_policies", "act_and_audit")
        b.add_edge("act_and_audit", END)
        return b.compile()

    def _node_detect(self, state: RCState) -> dict:
        old_doc = state.get("old_doc")
        new_doc = state["new_doc"]
        kind, diffs = compute_clause_diff(old_doc, new_doc)
        return {"change_kind": kind, "clause_diffs": diffs}

    def _node_guard(self, state: RCState) -> dict:
        if state.get("change_kind") == "unchanged":
            return {"sanitized_text": "", "guardrail_blocked": False, "guardrail_status": "skipped_unchanged"}
        new_doc = state["new_doc"]
        combined = f"{new_doc.title}\n{new_doc.raw_text}"
        res = self.gateway.check_guardrail(combined)
        return {
            "sanitized_text": res.sanitized_text,
            "guardrail_blocked": res.blocked,
            "guardrail_status": res.status,
        }

    def _node_understand(self, state: RCState) -> dict:
        if state.get("change_kind") == "unchanged":
            return {}
        doc = state["new_doc"]
        text = state.get("sanitized_text") or doc.raw_text
        if state.get("guardrail_blocked"):
            return {
                "tags": classify_tags(doc.title, doc.doc_type),
                "effective_date": None,
                "consultation_deadline": None,
                "summary": "Regulatory document flagged by input guardrail (indirect prompt injection pattern detected). Routed for manual compliance officer review.",
                "model_id": "guardrail-block",
                "impact": "high",
            }
        eff, con = extract_dates(text)
        diff_text = " ".join((d.new_text or d.old_text or "") for d in state.get("clause_diffs", []))
        tags = classify_tags(doc.title, f"{diff_text} {text}")
        summary, model_id = self.gateway.summarize_change(
            doc.title,
            state["change_kind"],
            state.get("clause_diffs", []),
            tags,
            eff,
            con,
        )
        impact = rate_impact(doc.doc_type, state["change_kind"], f"{doc.title} {text}", tags)
        return {
            "tags": tags,
            "effective_date": eff,
            "consultation_deadline": con,
            "summary": summary,
            "model_id": model_id,
            "impact": impact,
        }

    def _node_map_policies(self, state: RCState) -> dict:
        if state.get("change_kind") == "unchanged" or state.get("guardrail_blocked"):
            return {"mappings": [], "primary_owner": "Chief Compliance Officer"}
        doc = state["new_doc"]
        tags = state.get("tags", [])
        diffs = state.get("clause_diffs", [])
        # Build focused query from changed clauses + title.
        focus_clause = diffs[0] if diffs else None
        query_text = f"{doc.title} " + " ".join(
            (d.new_text or d.old_text or "") for d in diffs[:4]
        )
        hits = self.store.search(query_text, tags=tags, top_k=self.config.rag.top_k)
        mappings: list[PolicyMapping] = []
        for h in hits:
            if h.similarity < self.config.rag.min_similarity:
                continue
            reg_clause = focus_clause.clause_id if focus_clause else "0.1"
            # Pick best-matching specific clause when multiple clauses changed.
            if len(diffs) > 1:
                best_sim = -1.0
                for d in diffs:
                    c_txt = (d.new_text or d.old_text or "").lower()
                    p_words = set(h.chunk.heading.lower().split() + h.chunk.content.lower().split())
                    overlap = sum(1 for w in p_words if len(w) > 4 and w in c_txt)
                    if overlap > best_sim:
                        best_sim = float(overlap)
                        reg_clause = d.clause_id
            mappings.append(
                PolicyMapping(
                    reg_doc_id=doc.doc_id,
                    reg_clause=reg_clause,
                    policy_id=h.chunk.policy_id,
                    policy_title=h.chunk.title,
                    policy_section=h.chunk.section,
                    policy_version=h.chunk.version,
                    owner=h.chunk.owner,
                    similarity=round(h.similarity, 4),
                    rationale=(
                        f"{doc.doc_id} clause {reg_clause} aligns with {h.chunk.policy_id} "
                        f"§{h.chunk.section} ({h.chunk.heading}) under {', '.join(tags)}."
                    ),
                )
            )
        owner = mappings[0].owner if mappings else "Chief Compliance Officer"
        return {"mappings": mappings, "primary_owner": owner}

    def _node_act_and_audit(self, state: RCState) -> dict:
        doc = state["new_doc"]
        kind = state["change_kind"]
        if kind == "unchanged":
            if self.db is not None:
                self.db.save_document(doc)
            return {"change": None}

        impact: ImpactLevel = state["impact"]
        change_id = f"CHG-{doc.doc_id}-{doc.version}-{uuid4().hex[:6]}"
        # High-impact items MUST wait for compliance officer approval before Jira ticket dispatch.
        status: ChangeStatus = "awaiting_approval" if impact == "high" else "open"
        change = RegChange(
            change_id=change_id,
            doc_id=doc.doc_id,
            regulator=doc.regulator,
            doc_type=doc.doc_type,
            title=doc.title,
            url=doc.url,
            version=doc.version,
            change_kind=kind,
            clause_diffs=state.get("clause_diffs", []),
            summary=state["summary"],
            tags=state.get("tags", []),
            effective_date=state.get("effective_date"),
            consultation_deadline=state.get("consultation_deadline"),
            impact=impact,
            mappings=state.get("mappings", []),
            primary_owner=state.get("primary_owner", "Chief Compliance Officer"),
            guardrail_status=state.get("guardrail_status", "passed"),
            model_id=state.get("model_id", "mock-deterministic-v1"),
            status=status,
        )

        if self.jira is not None and impact != "high":
            ticket = self.jira.create_ticket(change)
            change = change.model_copy(update={"ticket_id": ticket.ticket_id, "status": "ticketed"})

        if self.db is not None:
            self.db.save_document(doc)
            self.db.save_change(change)

        if self.audit is not None:
            sources = [f"{doc.doc_id}@{doc.version}"] + [
                f"{m.policy_id}:{m.policy_section}@{m.policy_version}" for m in change.mappings
            ]
            self.audit.append(
                event_type=f"change_{kind}",
                doc_id=doc.doc_id,
                change_id=change.change_id,
                sources_used=sources,
                model_id=change.model_id,
                guardrail_status=change.guardrail_status,
                actor="rcm-agent",
                payload_summary=(
                    f"[{change.impact.upper()}] {change.title} | status={change.status} "
                    f"| ticket={change.ticket_id or 'awaiting_approval'}"
                ),
            )
        return {"change": change}

    def process_document(self, new_doc: RegDocument, old_doc: RegDocument | None = None) -> RegChange | None:
        if old_doc is None and self.db is not None:
            old_doc = self.db.get_document(new_doc.doc_id)
        result = self.graph.invoke({"old_doc": old_doc, "new_doc": new_doc})
        change: RegChange | None = result.get("change")
        return change
