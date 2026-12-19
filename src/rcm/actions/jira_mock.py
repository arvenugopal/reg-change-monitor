"""Jira mock adapter enforcing due dates from effective dates and compliance approval gate."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from rcm.models import JiraTicket, RegChange
from rcm.storage.db import DatabaseStore


def _compute_due_date(change: RegChange) -> str:
    if change.effective_date:
        return change.effective_date
    if change.consultation_deadline:
        return change.consultation_deadline
    return (datetime.now(UTC).date() + timedelta(days=30)).isoformat()


class JiraMockClient:
    def __init__(self, db: DatabaseStore, project_key: str = "REGCOMP") -> None:
        self.db = db
        self.project_key = project_key

    def create_ticket(self, change: RegChange, *, approved_by: str | None = None) -> JiraTicket:
        if change.impact == "high" and not approved_by:
            raise PermissionError(
                f"High-impact change {change.change_id} requires compliance officer approval before ticket dispatch."
            )
        seq = len(self.db.list_tickets()) + 1
        ticket_id = f"{self.project_key}-{100 + seq}"
        priority_map: dict[str, Literal["High", "Medium", "Low"]] = {
            "high": "High",
            "medium": "Medium",
            "low": "Low",
        }
        cite_lines = [
            f"- {m.reg_doc_id} clause {m.reg_clause} -> {m.policy_id} §{m.policy_section} (v{m.policy_version}): {m.rationale}"
            for m in change.mappings
        ]
        description = (
            f"{change.summary}\n\n"
            f"Source URL: {change.url}\n"
            f"Impact: {change.impact.upper()}\n"
            f"Approved by: {approved_by or 'Auto-routed (medium/low impact)'}\n\n"
            "Mapped Internal Policy Clauses:\n" + ("\n".join(cite_lines) or "- Pending manual review")
        )
        ticket = JiraTicket(
            ticket_id=ticket_id,
            project_key=self.project_key,
            change_id=change.change_id,
            doc_id=change.doc_id,
            summary=f"[{change.regulator}] {change.doc_id}: {change.title[:100]}",
            description=description,
            owner=change.primary_owner,
            priority=priority_map.get(change.impact, "Medium"),
            due_date=_compute_due_date(change),
            reg_url=change.url,
        )
        self.db.save_ticket(ticket)
        return ticket
