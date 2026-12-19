"""Integration test enforcing the 30-case real MAS & BNM evaluation CI gate."""

from __future__ import annotations

from rcm.eval.runner import run_eval


def test_30_case_mas_bnm_eval_ci_gate() -> None:
    report = run_eval(llm_mode="mock")
    assert report["metrics"]["total_cases"] == 30
    assert report["passed"] is True, f"Eval failed: {report}"
