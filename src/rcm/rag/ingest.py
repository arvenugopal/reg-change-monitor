"""Section-aware Markdown internal policy loader."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

from rcm.models import PolicyChunk
from rcm.rag.embeddings import Embedder

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
SECTION_RE = re.compile(r"^##\s+([0-9]+(?:\.[0-9]+)*)\s+(.+)$", re.MULTILINE)


def load_policy_file(path: Path, embedder: Embedder) -> list[PolicyChunk]:
    raw = path.read_text(encoding="utf-8")
    fm = FRONTMATTER_RE.match(raw)
    meta = (yaml.safe_load(fm.group(1)) or {}) if fm else {}
    body = raw[fm.end() :] if fm else raw

    policy_id = str(meta.get("policy_id", path.stem.upper()))
    title = str(meta.get("title", path.stem))
    owner = str(meta.get("owner", "Compliance Team"))
    version = str(meta.get("version", "1.0"))
    review_date = date.fromisoformat(str(meta.get("review_date", "2026-01-01")))
    domain_tags = [str(t) for t in meta.get("domain_tags", [])]

    matches = list(SECTION_RE.finditer(body))
    chunks: list[PolicyChunk] = []
    for idx, match in enumerate(matches):
        section = match.group(1).strip()
        heading = match.group(2).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        content = body[start:end].strip()
        embed_text = f"{title} {heading} {' '.join(domain_tags)} {content}"
        chunks.append(
            PolicyChunk(
                chunk_id=f"{policy_id}:{section}",
                policy_id=policy_id,
                title=title,
                section=section,
                heading=heading,
                owner=owner,
                version=version,
                review_date=review_date,
                domain_tags=domain_tags,
                content=content,
                embedding=embedder.embed(embed_text),
            )
        )
    return chunks


def load_policy_directory(directory: Path, embedder: Embedder) -> list[PolicyChunk]:
    chunks: list[PolicyChunk] = []
    for path in sorted(directory.glob("*.md")):
        chunks.extend(load_policy_file(path, embedder))
    return chunks
