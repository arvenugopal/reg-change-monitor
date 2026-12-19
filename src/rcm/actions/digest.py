"""Weekly regulatory digest email generator (mock outbox + DB archive)."""

from __future__ import annotations

import html
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from rcm.models import DigestReport, RegChange
from rcm.storage.db import DatabaseStore


def generate_weekly_digest(
    *,
    db: DatabaseStore,
    changes: list[RegChange],
    recipients: list[str],
    outbox_dir: Path | None = None,
) -> DigestReport:
    today = datetime.now(UTC).date().isoformat()
    digest_id = f"DIG-{today.replace('-', '')}-{uuid4().hex[:6]}"
    awaiting = [c for c in changes if c.status == "awaiting_approval"]
    open_items = [c for c in changes if c.status != "closed" and c.status != "rejected"]

    subject = (
        f"[MAS/BNM Reg Digest {today}] {len(open_items)} open changes "
        f"({len(awaiting)} awaiting compliance approval)"
    )

    text_lines = [
        subject,
        "=" * len(subject),
        "",
        f"Total open changes: {len(open_items)}",
        f"Awaiting compliance officer approval (high impact): {len(awaiting)}",
        "",
    ]
    rows_html: list[str] = []
    for c in open_items:
        due = c.effective_date or c.consultation_deadline or "TBD"
        tags = ", ".join(c.tags)
        text_lines.append(
            f"- [{c.regulator} | {c.impact.upper()}] {c.doc_id}: {c.title} | Tags: {tags} | "
            f"Owner: {c.primary_owner} | Due: {due} | Status: {c.status} | Ticket: {c.ticket_id or 'Pending'}"
        )
        rows_html.append(
            "<tr>"
            f"<td>{html.escape(c.regulator)}</td>"
            f"<td>{html.escape(c.doc_id)}</td>"
            f"<td>{html.escape(c.title)}</td>"
            f"<td>{html.escape(c.impact.upper())}</td>"
            f"<td>{html.escape(tags)}</td>"
            f"<td>{html.escape(c.primary_owner)}</td>"
            f"<td>{html.escape(due)}</td>"
            f"<td>{html.escape(c.status)}</td>"
            f"<td>{html.escape(c.ticket_id or 'Pending')}</td>"
            "</tr>"
        )

    body_text = "\n".join(text_lines) + "\n"
    body_html = (
        "<html><body>"
        f"<h2>{html.escape(subject)}</h2>"
        "<p>Synthetic reference build digest generated from public MAS/BNM snapshots.</p>"
        "<table border='1' cellpadding='6' cellspacing='0'>"
        "<thead><tr><th>Regulator</th><th>Doc ID</th><th>Title</th><th>Impact</th>"
        "<th>Tags</th><th>Owner</th><th>Deadline</th><th>Status</th><th>Ticket</th></tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody></table></body></html>"
    )
    report = DigestReport(
        digest_id=digest_id,
        subject=subject,
        recipients=recipients,
        open_count=len(open_items),
        awaiting_approval_count=len(awaiting),
        body_text=body_text,
        body_html=body_html,
    )
    db.save_digest(report)
    if outbox_dir is not None:
        outbox_dir.mkdir(parents=True, exist_ok=True)
        (outbox_dir / f"{digest_id}.html").write_text(body_html, encoding="utf-8")
        (outbox_dir / f"{digest_id}.txt").write_text(body_text, encoding="utf-8")
    return report
