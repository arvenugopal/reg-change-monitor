"""Clause-level diff engine detecting new documents, changed versions, and unchanged documents."""

from __future__ import annotations

from rcm.models import ChangeKind, ClauseDiff, RegDocument


def _normalize(text: str) -> str:
    return " ".join(text.split())


def compute_clause_diff(
    old_doc: RegDocument | None,
    new_doc: RegDocument,
) -> tuple[ChangeKind, list[ClauseDiff]]:
    if old_doc is None:
        diffs = [
            ClauseDiff(clause_id=cid, operation="added", old_text=None, new_text=text)
            for cid, text in sorted(new_doc.clauses.items())
        ]
        return "new", diffs

    if old_doc.sha256 == new_doc.sha256:
        return "unchanged", []

    all_ids = sorted(set(old_doc.clauses.keys()) | set(new_doc.clauses.keys()))
    diffs = []
    for cid in all_ids:
        old_val = old_doc.clauses.get(cid)
        new_val = new_doc.clauses.get(cid)
        if old_val is None and new_val is not None:
            diffs.append(ClauseDiff(clause_id=cid, operation="added", old_text=None, new_text=new_val))
        elif old_val is not None and new_val is None:
            diffs.append(ClauseDiff(clause_id=cid, operation="removed", old_text=old_val, new_text=None))
        elif old_val is not None and new_val is not None and _normalize(old_val) != _normalize(new_val):
            diffs.append(ClauseDiff(clause_id=cid, operation="modified", old_text=old_val, new_text=new_val))

    if not diffs:
        return "unchanged", []
    return "changed", diffs
