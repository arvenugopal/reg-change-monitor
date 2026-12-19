"""SQLAlchemy persistence for regulatory docs, changes, Jira mock tickets, digests, and audit trail."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import Column, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from rcm.models import ClauseDiff, DigestReport, JiraTicket, PolicyMapping, RegChange, RegDocument

Base = declarative_base()


class RegDocumentRow(Base):  # type: ignore[valid-type, misc]
    __tablename__ = "rcm_documents"
    doc_id = Column(String(128), primary_key=True)
    regulator = Column(String(16), nullable=False)
    doc_type = Column(String(64), nullable=False)
    title = Column(String(512), nullable=False)
    url = Column(String(1024), nullable=False)
    version = Column(String(64), nullable=False)
    published_date = Column(String(32), nullable=False)
    fetched_at = Column(DateTime(timezone=True), nullable=False)
    content_type = Column(String(128), nullable=False)
    sha256 = Column(String(64), nullable=False)
    raw_path = Column(String(512), nullable=False, default="")
    raw_text = Column(Text, nullable=False)
    clauses_json = Column(Text, nullable=False)


class RegChangeRow(Base):  # type: ignore[valid-type, misc]
    __tablename__ = "rcm_changes"
    change_id = Column(String(128), primary_key=True)
    doc_id = Column(String(128), nullable=False, index=True)
    regulator = Column(String(16), nullable=False)
    doc_type = Column(String(64), nullable=False)
    title = Column(String(512), nullable=False)
    url = Column(String(1024), nullable=False)
    version = Column(String(64), nullable=False)
    change_kind = Column(String(32), nullable=False)
    clause_diffs_json = Column(Text, nullable=False)
    summary = Column(Text, nullable=False)
    tags_json = Column(Text, nullable=False)
    effective_date = Column(String(32), nullable=True)
    consultation_deadline = Column(String(32), nullable=True)
    impact = Column(String(16), nullable=False)
    mappings_json = Column(Text, nullable=False)
    primary_owner = Column(String(256), nullable=False)
    guardrail_status = Column(String(64), nullable=False)
    model_id = Column(String(128), nullable=False)
    status = Column(String(32), nullable=False)
    ticket_id = Column(String(64), nullable=True)
    approved_by = Column(String(128), nullable=True)
    approval_comment = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class TicketRow(Base):  # type: ignore[valid-type, misc]
    __tablename__ = "rcm_tickets"
    ticket_id = Column(String(64), primary_key=True)
    project_key = Column(String(32), nullable=False)
    change_id = Column(String(128), nullable=False, index=True)
    doc_id = Column(String(128), nullable=False)
    summary = Column(String(512), nullable=False)
    description = Column(Text, nullable=False)
    owner = Column(String(256), nullable=False)
    priority = Column(String(16), nullable=False)
    due_date = Column(String(32), nullable=False)
    reg_url = Column(String(1024), nullable=False)
    status = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class DigestRow(Base):  # type: ignore[valid-type, misc]
    __tablename__ = "rcm_digests"
    digest_id = Column(String(64), primary_key=True)
    subject = Column(String(512), nullable=False)
    recipients_json = Column(Text, nullable=False)
    open_count = Column(Integer, nullable=False)
    awaiting_approval_count = Column(Integer, nullable=False)
    body_text = Column(Text, nullable=False)
    body_html = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class AuditLogRow(Base):  # type: ignore[valid-type, misc]
    __tablename__ = "rcm_audit_log"
    seq = Column(Integer, primary_key=True, autoincrement=True)
    event_type = Column(String(64), nullable=False)
    doc_id = Column(String(128), nullable=False)
    change_id = Column(String(128), nullable=False)
    sources_json = Column(Text, nullable=False)
    model_id = Column(String(128), nullable=False)
    guardrail_status = Column(String(64), nullable=False)
    actor = Column(String(128), nullable=False)
    payload_summary = Column(Text, nullable=False)
    timestamp = Column(String(64), nullable=False)
    prev_hash = Column(String(64), nullable=False)
    entry_hash = Column(String(64), nullable=False)


def _row_to_doc(r: Any) -> RegDocument:
    return RegDocument(
        doc_id=str(r.doc_id),
        regulator=str(r.regulator),  # type: ignore[arg-type]
        doc_type=str(r.doc_type),
        title=str(r.title),
        url=str(r.url),
        version=str(r.version),
        published_date=str(r.published_date),
        fetched_at=r.fetched_at,
        content_type=str(r.content_type),
        sha256=str(r.sha256),
        raw_path=str(r.raw_path),
        raw_text=str(r.raw_text),
        clauses=json.loads(r.clauses_json),
    )


def _row_to_change(r: Any) -> RegChange:
    return RegChange(
        change_id=str(r.change_id),
        doc_id=str(r.doc_id),
        regulator=str(r.regulator),  # type: ignore[arg-type]
        doc_type=str(r.doc_type),
        title=str(r.title),
        url=str(r.url),
        version=str(r.version),
        change_kind=str(r.change_kind),  # type: ignore[arg-type]
        clause_diffs=[ClauseDiff.model_validate(d) for d in json.loads(r.clause_diffs_json)],
        summary=str(r.summary),
        tags=json.loads(r.tags_json),
        effective_date=str(r.effective_date) if r.effective_date else None,
        consultation_deadline=str(r.consultation_deadline) if r.consultation_deadline else None,
        impact=str(r.impact),  # type: ignore[arg-type]
        mappings=[PolicyMapping.model_validate(m) for m in json.loads(r.mappings_json)],
        primary_owner=str(r.primary_owner),
        guardrail_status=str(r.guardrail_status),
        model_id=str(r.model_id),
        status=str(r.status),  # type: ignore[arg-type]
        ticket_id=str(r.ticket_id) if r.ticket_id else None,
        approved_by=str(r.approved_by) if r.approved_by else None,
        approval_comment=str(r.approval_comment) if r.approval_comment else None,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


class DatabaseStore:
    def __init__(self, database_url: str = "sqlite:///./rcm_local.db") -> None:
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine)

    def get_document(self, doc_id: str) -> RegDocument | None:
        with self.session_factory() as session:
            row = session.query(RegDocumentRow).filter(RegDocumentRow.doc_id == doc_id).first()
            return _row_to_doc(row) if row else None

    def save_document(self, doc: RegDocument) -> None:
        with self.session_factory() as session:
            session.merge(
                RegDocumentRow(
                    doc_id=doc.doc_id,
                    regulator=doc.regulator,
                    doc_type=doc.doc_type,
                    title=doc.title,
                    url=doc.url,
                    version=doc.version,
                    published_date=doc.published_date,
                    fetched_at=doc.fetched_at,
                    content_type=doc.content_type,
                    sha256=doc.sha256,
                    raw_path=doc.raw_path,
                    raw_text=doc.raw_text,
                    clauses_json=json.dumps(doc.clauses),
                )
            )
            session.commit()

    def save_change(self, change: RegChange) -> None:
        with self.session_factory() as session:
            session.merge(
                RegChangeRow(
                    change_id=change.change_id,
                    doc_id=change.doc_id,
                    regulator=change.regulator,
                    doc_type=change.doc_type,
                    title=change.title,
                    url=change.url,
                    version=change.version,
                    change_kind=change.change_kind,
                    clause_diffs_json=json.dumps([d.model_dump(mode="json") for d in change.clause_diffs]),
                    summary=change.summary,
                    tags_json=json.dumps(change.tags),
                    effective_date=change.effective_date,
                    consultation_deadline=change.consultation_deadline,
                    impact=change.impact,
                    mappings_json=json.dumps([m.model_dump(mode="json") for m in change.mappings]),
                    primary_owner=change.primary_owner,
                    guardrail_status=change.guardrail_status,
                    model_id=change.model_id,
                    status=change.status,
                    ticket_id=change.ticket_id,
                    approved_by=change.approved_by,
                    approval_comment=change.approval_comment,
                    created_at=change.created_at,
                    updated_at=change.updated_at,
                )
            )
            session.commit()

    def get_change(self, change_id: str) -> RegChange | None:
        with self.session_factory() as session:
            row = session.query(RegChangeRow).filter(RegChangeRow.change_id == change_id).first()
            return _row_to_change(row) if row else None

    def list_changes(self, status: str | None = None, impact: str | None = None) -> list[RegChange]:
        with self.session_factory() as session:
            q = session.query(RegChangeRow)
            if status:
                q = q.filter(RegChangeRow.status == status)
            if impact:
                q = q.filter(RegChangeRow.impact == impact)
            rows = q.order_by(RegChangeRow.created_at.desc()).all()
            return [_row_to_change(r) for r in rows]

    def save_ticket(self, ticket: JiraTicket) -> None:
        with self.session_factory() as session:
            session.merge(
                TicketRow(
                    ticket_id=ticket.ticket_id,
                    project_key=ticket.project_key,
                    change_id=ticket.change_id,
                    doc_id=ticket.doc_id,
                    summary=ticket.summary,
                    description=ticket.description,
                    owner=ticket.owner,
                    priority=ticket.priority,
                    due_date=ticket.due_date,
                    reg_url=ticket.reg_url,
                    status=ticket.status,
                    created_at=ticket.created_at,
                )
            )
            session.commit()

    def list_tickets(self) -> list[JiraTicket]:
        with self.session_factory() as session:
            rows = session.query(TicketRow).order_by(TicketRow.created_at.desc()).all()
            return [
                JiraTicket(
                    ticket_id=str(r.ticket_id),
                    project_key=str(r.project_key),
                    change_id=str(r.change_id),
                    doc_id=str(r.doc_id),
                    summary=str(r.summary),
                    description=str(r.description),
                    owner=str(r.owner),
                    priority=str(r.priority),
                    due_date=str(r.due_date),
                    reg_url=str(r.reg_url),
                    status=str(r.status),
                    created_at=r.created_at,
                )
                for r in rows
            ]

    def save_digest(self, digest: DigestReport) -> None:
        with self.session_factory() as session:
            session.merge(
                DigestRow(
                    digest_id=digest.digest_id,
                    subject=digest.subject,
                    recipients_json=json.dumps(digest.recipients),
                    open_count=digest.open_count,
                    awaiting_approval_count=digest.awaiting_approval_count,
                    body_text=digest.body_text,
                    body_html=digest.body_html,
                    created_at=digest.created_at,
                )
            )
            session.commit()

    def list_digests(self) -> list[DigestReport]:
        with self.session_factory() as session:
            rows = session.query(DigestRow).order_by(DigestRow.created_at.desc()).all()
            return [
                DigestReport(
                    digest_id=str(r.digest_id),
                    subject=str(r.subject),
                    recipients=json.loads(r.recipients_json),
                    open_count=int(r.open_count),
                    awaiting_approval_count=int(r.awaiting_approval_count),
                    body_text=str(r.body_text),
                    body_html=str(r.body_html),
                    created_at=r.created_at,
                )
                for r in rows
            ]
