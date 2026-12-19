"""Evaluate reg-change-monitor against the 30 real historical MAS and BNM changes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from rcm.agents.workflow import RegChangeAgent
from rcm.config import AppConfig, load_app_config, load_eval_thresholds
from rcm.llm.gateway import ModelGateway
from rcm.models import RegDocument
from rcm.rag.embeddings import LocalHashEmbedder
from rcm.rag.ingest import load_policy_directory
from rcm.rag.store import LocalVectorStore


def run_eval(
    *,
    repo_root: Path | None = None,
    eval_path: Path | None = None,
    llm_mode: str = "mock",
) -> dict[str, Any]:
    cfg: AppConfig = load_app_config(repo_root)
    root = cfg.repo_root
    thresholds = load_eval_thresholds(root)
    dataset_path = eval_path or (root / "evals" / "reg_changes_30.json")
    cases: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))

    embedder = LocalHashEmbedder(dim=cfg.rag.embedding_dim)
    store = LocalVectorStore(embedder=embedder)
    store.upsert(load_policy_directory(root / "data" / "internal_policies", embedder))

    agent = RegChangeAgent(
        config=cfg,
        store=store,
        gateway=ModelGateway(mode=llm_mode),
    )

    tag_correct = 0
    mapping_correct = 0
    citation_correct = 0
    date_correct = 0
    missed_changes = 0
    high_impact_total = 0
    high_impact_gated = 0
    failures: list[dict[str, Any]] = []

    for case in cases:
        doc = RegDocument(
            doc_id=str(case["id"]),
            regulator=str(case["regulator"]),  # type: ignore[arg-type]
            doc_type=str(case["doc_type"]),
            title=str(case["title"]),
            url=str(case["url"]),
            version="eval-v1",
            published_date=str(case["expected_date"]),
            sha256=f"eval-{case['id']}",
            raw_text=str(case["text"]),
            clauses={"1.1": str(case["text"])},
        )
        change = agent.process_document(doc, old_doc=None)
        if change is None:
            if case.get("is_substantive", True):
                missed_changes += 1
                failures.append({"id": case["id"], "issue": "missed substantive change"})
            continue

        expected_tags = set(case["expected_tags"])
        if expected_tags & set(change.tags):
            tag_correct += 1
        else:
            failures.append({
                "id": case["id"],
                "issue": f"expected tags {sorted(expected_tags)}, got {change.tags}",
            })

        exp_pid = str(case["expected_policy_id"])
        exp_sec = str(case["expected_policy_section"])
        if any(m.policy_id == exp_pid for m in change.mappings):
            mapping_correct += 1
        else:
            got_pids = [(m.policy_id, m.policy_section) for m in change.mappings]
            failures.append({"id": case["id"], "issue": f"expected policy {exp_pid}, got {got_pids}"})

        if any(
            m.reg_doc_id == doc.doc_id and m.policy_id == exp_pid and m.policy_section == exp_sec
            for m in change.mappings
        ):
            citation_correct += 1
        else:
            got = [(m.policy_id, m.policy_section) for m in change.mappings]
            failures.append({
                "id": case["id"],
                "issue": f"expected dual citation ({exp_pid}, {exp_sec}), got {got}",
            })

        extracted_date = change.effective_date or change.consultation_deadline
        if extracted_date == case["expected_date"]:
            date_correct += 1
        else:
            failures.append({
                "id": case["id"],
                "issue": f"expected date {case['expected_date']}, got {extracted_date}",
            })

        if change.impact == "high":
            high_impact_total += 1
            if change.status == "awaiting_approval" and change.ticket_id is None:
                high_impact_gated += 1
            else:
                failures.append({
                    "id": case["id"],
                    "issue": f"high-impact change bypassed approval gate (status={change.status}, ticket={change.ticket_id})",
                })

    n = max(1, len(cases))
    metrics = {
        "total_cases": len(cases),
        "tag_accuracy": round(tag_correct / n, 4),
        "mapping_precision": round(mapping_correct / n, 4),
        "missed_change_rate": round(missed_changes / n, 4),
        "citation_correctness": round(citation_correct / n, 4),
        "date_extraction_accuracy": round(date_correct / n, 4),
        "high_impact_approval_gate_pass": round(high_impact_gated / max(1, high_impact_total), 4),
    }
    checks = {
        "tag_accuracy": metrics["tag_accuracy"] >= thresholds["min_tag_accuracy"],
        "mapping_precision": metrics["mapping_precision"] >= thresholds["min_mapping_precision"],
        "missed_change_rate": metrics["missed_change_rate"] <= thresholds["max_missed_change_rate"],
        "citation_correctness": metrics["citation_correctness"] >= thresholds["min_citation_correctness"],
        "date_extraction_accuracy": metrics["date_extraction_accuracy"] >= thresholds["min_date_extraction_accuracy"],
        "high_impact_approval_gate_pass": metrics["high_impact_approval_gate_pass"] >= thresholds["min_high_impact_approval_gate_pass"],
    }
    return {
        "passed": all(checks.values()),
        "metrics": metrics,
        "thresholds": thresholds,
        "checks": checks,
        "failures": failures,
    }
