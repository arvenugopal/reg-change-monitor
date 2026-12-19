"""Extract normalized text and numbered clauses from regulatory PDF and HTML artifacts."""

from __future__ import annotations

import io
import re

from bs4 import BeautifulSoup
from pypdf import PdfReader

CLAUSE_RE = re.compile(r"^\s*(\d+\.\d+(?:\.\d+)?)\s+([^:\n]{2,80}:?.*)$")
EFFECTIVE_DATE_RE = re.compile(
    r"(?:effective\s+date|takes?\s+effect(?:\s+on)?)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)
CONSULT_DEADLINE_RE = re.compile(
    r"(?:consultation\s+deadline|feedback\s+due|comments?\s+by)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)


def extract_text_from_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    parts: list[str] = []
    for page in reader.pages:
        txt = page.extract_text() or ""
        if txt.strip():
            parts.append(txt.strip())
    return "\n".join(parts)


def extract_text_from_html(data: bytes) -> str:
    soup = BeautifulSoup(data.decode("utf-8", errors="replace"), "html.parser")
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]
    return "\n".join(lines)


def extract_text(data: bytes, content_type: str, filename: str = "") -> str:
    lower_name = filename.lower()
    if "pdf" in content_type.lower() or lower_name.endswith(".pdf"):
        return extract_text_from_pdf(data)
    return extract_text_from_html(data)


def split_clauses(text: str) -> dict[str, str]:
    clauses: dict[str, str] = {}
    current_id: str | None = None
    buffer: list[str] = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = CLAUSE_RE.match(line)
        if match:
            if current_id is not None and buffer:
                clauses[current_id] = " ".join(buffer).strip()
            current_id = match.group(1).strip()
            buffer = [match.group(2).strip()]
        elif current_id is not None:
            if line.startswith(("Document ID:", "Regulator:")):
                continue
            buffer.append(line)

    if current_id is not None and buffer:
        clauses[current_id] = " ".join(buffer).strip()

    if not clauses and text.strip():
        clauses["0.1"] = " ".join(text.split())
    return clauses


def extract_dates(text: str) -> tuple[str | None, str | None]:
    eff_match = EFFECTIVE_DATE_RE.search(text)
    con_match = CONSULT_DEADLINE_RE.search(text)
    return (
        eff_match.group(1) if eff_match else None,
        con_match.group(1) if con_match else None,
    )
