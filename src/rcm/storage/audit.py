"""Tamper-evident SHA-256 hash-chained audit trail."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from rcm.models import AuditEntry
from rcm.storage.db import AuditLogRow, DatabaseStore

GENESIS_HASH = "0" * 64


def _compute_hash(prev_hash: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode()).hexdigest()


class AuditLogger:
    def __init__(self, db: DatabaseStore) -> None:
        self.db = db

    def append(
        self,
        *,
        event_type: str,
        doc_id: str,
        change_id: str,
        sources_used: list[str],
        model_id: str,
        guardrail_status: str,
        actor: str,
        payload_summary: str,
    ) -> AuditEntry:
        ts = datetime.now(UTC).isoformat()
        with self.db.session_factory() as session:
            last = session.query(AuditLogRow).order_by(AuditLogRow.seq.desc()).first()
            prev_hash = str(last.entry_hash) if last else GENESIS_HASH
            payload = {
                "event_type": event_type,
                "doc_id": doc_id,
                "change_id": change_id,
                "sources_used": sources_used,
                "model_id": model_id,
                "guardrail_status": guardrail_status,
                "actor": actor,
                "payload_summary": payload_summary,
                "timestamp": ts,
            }
            entry_hash = _compute_hash(prev_hash, payload)
            row = AuditLogRow(
                event_type=event_type,
                doc_id=doc_id,
                change_id=change_id,
                sources_json=json.dumps(sources_used),
                model_id=model_id,
                guardrail_status=guardrail_status,
                actor=actor,
                payload_summary=payload_summary,
                timestamp=ts,
                prev_hash=prev_hash,
                entry_hash=entry_hash,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return AuditEntry(
                seq=int(row.seq),
                event_type=event_type,
                doc_id=doc_id,
                change_id=change_id,
                sources_used=sources_used,
                model_id=model_id,
                guardrail_status=guardrail_status,
                actor=actor,
                payload_summary=payload_summary,
                timestamp=ts,
                prev_hash=prev_hash,
                entry_hash=entry_hash,
            )

    def list_entries(self) -> list[AuditEntry]:
        with self.db.session_factory() as session:
            rows = session.query(AuditLogRow).order_by(AuditLogRow.seq.asc()).all()
            return [
                AuditEntry(
                    seq=int(r.seq),
                    event_type=str(r.event_type),
                    doc_id=str(r.doc_id),
                    change_id=str(r.change_id),
                    sources_used=json.loads(r.sources_json),
                    model_id=str(r.model_id),
                    guardrail_status=str(r.guardrail_status),
                    actor=str(r.actor),
                    payload_summary=str(r.payload_summary),
                    timestamp=str(r.timestamp),
                    prev_hash=str(r.prev_hash),
                    entry_hash=str(r.entry_hash),
                )
                for r in rows
            ]

    def verify_chain(self) -> dict[str, Any]:
        entries = self.list_entries()
        expected_prev = GENESIS_HASH
        for e in entries:
            if e.prev_hash != expected_prev:
                return {"valid": False, "checked": len(entries), "broken_seq": e.seq}
            payload = {
                "event_type": e.event_type,
                "doc_id": e.doc_id,
                "change_id": e.change_id,
                "sources_used": e.sources_used,
                "model_id": e.model_id,
                "guardrail_status": e.guardrail_status,
                "actor": e.actor,
                "payload_summary": e.payload_summary,
                "timestamp": e.timestamp,
            }
            if _compute_hash(e.prev_hash, payload) != e.entry_hash:
                return {"valid": False, "checked": len(entries), "broken_seq": e.seq}
            expected_prev = e.entry_hash
        return {"valid": True, "checked": len(entries), "broken_seq": None}
