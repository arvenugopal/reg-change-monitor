"""Unit tests for weekly digest generation and SHA-256 tamper-evident audit chain."""

from __future__ import annotations

from pathlib import Path

from rcm.actions.digest import generate_weekly_digest
from rcm.models import RegChange
from rcm.storage.audit import AuditLogger
from rcm.storage.db import AuditLogRow, DatabaseStore


def test_weekly_digest_writes_html_and_text(tmp_path: Path) -> None:
    db = DatabaseStore(f"sqlite:///{tmp_path / 'dig.db'}")
    chg = RegChange(
        change_id="CHG-1",
        doc_id="MAS-626",
        regulator="MAS",
        doc_type="notice",
        title="MAS Notice 626 Update",
        url="https://www.mas.gov.sg/regulation/notices/notice-626",
        version="v2",
        change_kind="changed",
        summary="Updated proliferation financing controls.",
        tags=["AML/CFT"],
        effective_date="2025-07-01",
        impact="high",
        status="awaiting_approval",
    )
    report = generate_weekly_digest(
        db=db,
        changes=[chg],
        recipients=["cco@finbank.example"],
        outbox_dir=tmp_path / "outbox",
    )
    assert report.open_count == 1
    assert report.awaiting_approval_count == 1
    assert (tmp_path / "outbox" / f"{report.digest_id}.html").exists()
    assert (tmp_path / "outbox" / f"{report.digest_id}.txt").exists()


def test_audit_chain_detects_tampering(tmp_path: Path) -> None:
    db = DatabaseStore(f"sqlite:///{tmp_path / 'audit.db'}")
    audit = AuditLogger(db)
    audit.append(
        event_type="change_changed",
        doc_id="MAS-626",
        change_id="CHG-1",
        sources_used=["MAS-626@v2", "INT-AML:1.1@3.2"],
        model_id="mock-deterministic-v1",
        guardrail_status="passed",
        actor="rcm-agent",
        payload_summary="Detected v2 diff",
    )
    audit.append(
        event_type="approval_and_ticket",
        doc_id="MAS-626",
        change_id="CHG-1",
        sources_used=["MAS-626@v2"],
        model_id="mock-deterministic-v1",
        guardrail_status="passed",
        actor="cco@finbank.example",
        payload_summary="Approved ticket REGCOMP-101",
    )
    assert audit.verify_chain() == {"valid": True, "checked": 2, "broken_seq": None}

    with db.session_factory() as session:
        row = session.query(AuditLogRow).filter(AuditLogRow.seq == 1).first()
        row.payload_summary = "Tampered summary"
        session.commit()

    res = audit.verify_chain()
    assert res["valid"] is False
    assert res["broken_seq"] == 1
