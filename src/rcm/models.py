"""Core Pydantic domain models for Regulatory Change Monitor."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel, Field

RegTag = Literal[
    "AML/CFT",
    "technology risk",
    "outsourcing",
    "data protection",
    "capital",
    "conduct",
]
ImpactLevel = Literal["high", "medium", "low"]
ChangeKind = Literal["new", "changed", "unchanged"]
ClauseOp = Literal["added", "modified", "removed"]
ChangeStatus = Literal[
    "open",
    "awaiting_approval",
    "approved_ticketed",
    "ticketed",
    "rejected",
    "closed",
]


class RegDocument(BaseModel):
    doc_id: str
    regulator: Literal["MAS", "BNM"]
    doc_type: str
    title: str
    url: str
    version: str
    published_date: str
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    content_type: str = "application/pdf"
    sha256: str
    raw_path: str = ""
    raw_text: str = ""
    clauses: dict[str, str] = Field(default_factory=dict)
    etag: str | None = None
    last_modified: str | None = None


class ClauseDiff(BaseModel):
    clause_id: str
    operation: ClauseOp
    old_text: str | None = None
    new_text: str | None = None


class PolicyChunk(BaseModel):
    chunk_id: str
    policy_id: str
    title: str
    section: str
    heading: str = ""
    owner: str
    version: str
    review_date: date
    domain_tags: list[str] = Field(default_factory=list)
    content: str
    embedding: list[float] = Field(default_factory=list)


class RetrievedPolicy(BaseModel):
    chunk: PolicyChunk
    similarity: float


class PolicyMapping(BaseModel):
    reg_doc_id: str
    reg_clause: str
    policy_id: str
    policy_title: str
    policy_section: str
    policy_version: str
    owner: str
    similarity: float
    rationale: str


class RegChange(BaseModel):
    change_id: str
    doc_id: str
    regulator: Literal["MAS", "BNM"]
    doc_type: str
    title: str
    url: str
    version: str
    change_kind: ChangeKind
    clause_diffs: list[ClauseDiff] = Field(default_factory=list)
    summary: str
    tags: list[str] = Field(default_factory=list)
    effective_date: str | None = None
    consultation_deadline: str | None = None
    impact: ImpactLevel = "medium"
    mappings: list[PolicyMapping] = Field(default_factory=list)
    primary_owner: str = "Chief Compliance Officer"
    guardrail_status: str = "passed"
    model_id: str = "mock-deterministic-v1"
    status: ChangeStatus = "open"
    ticket_id: str | None = None
    approved_by: str | None = None
    approval_comment: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class JiraTicket(BaseModel):
    ticket_id: str
    project_key: str
    change_id: str
    doc_id: str
    summary: str
    description: str
    owner: str
    priority: Literal["High", "Medium", "Low"]
    due_date: str
    reg_url: str
    status: str = "Open"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ApprovalRequest(BaseModel):
    action: Literal["approve", "reject"]
    officer: str
    comment: str = ""


class DigestReport(BaseModel):
    digest_id: str
    subject: str
    recipients: list[str]
    open_count: int
    awaiting_approval_count: int
    body_text: str
    body_html: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AuditEntry(BaseModel):
    seq: int
    event_type: str
    doc_id: str
    change_id: str
    sources_used: list[str]
    model_id: str
    guardrail_status: str
    actor: str
    payload_summary: str
    timestamp: str
    prev_hash: str
    entry_hash: str
