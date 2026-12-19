"""Unit tests for LangGraph workflow and mandatory high-impact compliance officer approval gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from rcm.actions.jira_mock import JiraMockClient
from rcm.agents.workflow import RegChangeAgent
from rcm.collector.crawler import RegCrawler
from rcm.config import AppConfig
from rcm.llm.gateway import ModelGateway
from rcm.rag.store import LocalVectorStore
from rcm.storage.audit import AuditLogger
from rcm.storage.db import DatabaseStore


def test_high_impact_change_waits_for_approval_while_consultation_auto_tickets(
    tmp_path: Path, repo_root: Path, app_config: AppConfig, seeded_store: LocalVectorStore
) -> None:
    db = DatabaseStore(f"sqlite:///{tmp_path / 'wf.db'}")
    audit = AuditLogger(db)
    jira = JiraMockClient(db)
    crawler = RegCrawler(app_config.crawler, cache_dir=tmp_path / "cache", snapshots_dir=repo_root / "data" / "reg_snapshots")
    agent = RegChangeAgent(
        config=app_config,
        store=seeded_store,
        gateway=ModelGateway(mode="mock"),
        db=db,
        jira=jira,
        audit=audit,
    )

    v1 = {d.doc_id: d for d in crawler.collect_snapshots("v1")}
    v2 = {d.doc_id: d for d in crawler.collect_snapshots("v2")}

    # High-impact MAS-626 change MUST wait for approval with no ticket dispatched.
    chg_626 = agent.process_document(v2["MAS-626"], old_doc=v1["MAS-626"])
    assert chg_626 is not None
    assert chg_626.impact == "high"
    assert chg_626.status == "awaiting_approval"
    assert chg_626.ticket_id is None
    assert chg_626.effective_date == "2025-07-01"

    with pytest.raises(PermissionError, match="approval"):
        jira.create_ticket(chg_626)

    # Approving explicitly succeeds and sets due_date = effective_date.
    ticket = jira.create_ticket(chg_626, approved_by="cco@finbank.example")
    assert ticket.due_date == "2025-07-01"
    assert ticket.priority == "High"

    # Consultation paper (medium impact) auto-tickets with due_date = consultation_deadline.
    chg_ai = agent.process_document(v2["MAS-P017-2025"], old_doc=None)
    assert chg_ai is not None
    assert chg_ai.impact == "medium"
    assert chg_ai.status == "ticketed"
    assert chg_ai.ticket_id is not None
    assert chg_ai.consultation_deadline == "2026-01-31"
    assert audit.verify_chain()["valid"] is True
