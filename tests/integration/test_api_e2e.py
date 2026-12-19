"""End-to-end FastAPI integration tests covering v1->v2 crawl, diff, officer approval, ticket dispatch, digest, and audit."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from rcm.api.app import create_app


def test_api_end_to_end_pipeline(tmp_path: Path) -> None:
    app = create_app(
        database_url=f"sqlite:///{tmp_path / 'api.db'}",
        vector_backend="local",
        llm_mode="mock",
        cache_dir=tmp_path / "cache",
        outbox_dir=tmp_path / "outbox",
    )
    client = TestClient(app)

    assert client.get("/health").status_code == 200

    # Baseline v1 crawl (3 docs: MAS-626, BNM-RMIT, MAS-658)
    r1 = client.post("/crawl/snapshots/v1")
    assert r1.status_code == 200
    assert r1.json()["detected_changes"] == 3

    # Update v2 crawl (MAS-626 changed, BNM-RMIT changed, MAS-P017 new, BNM-FTFC new, MAS-658 unchanged)
    r2 = client.post("/crawl/snapshots/v2")
    assert r2.status_code == 200
    assert r2.json()["detected_changes"] == 4
    assert r2.json()["unchanged"] == 1

    # Approve one high-impact change and confirm Jira mock ticket is dispatched.
    pending = client.get("/changes", params={"status": "awaiting_approval"}).json()
    assert pending["count"] >= 3
    target_id = pending["changes"][0]["change_id"]
    dec = client.post(
        f"/changes/{target_id}/decision",
        json={"action": "approve", "officer": "cco@finbank.example", "comment": "Approved for remediation."},
    )
    assert dec.status_code == 200
    assert dec.json()["ticket"]["ticket_id"].startswith("REGCOMP-")

    # Weekly digest & tamper-evident audit verification.
    dig = client.post("/digest/send")
    assert dig.status_code == 200
    assert dig.json()["open_count"] >= 4

    ver = client.get("/audit/verify").json()
    assert ver["valid"] is True
    assert ver["checked"] >= 9
