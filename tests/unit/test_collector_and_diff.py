"""Unit tests for crawler SSRF allow-list, snapshot extraction, and clause-level diffing."""

from __future__ import annotations

from pathlib import Path

import pytest

from rcm.collector.crawler import RegCrawler, is_host_allowed
from rcm.config import AppConfig
from rcm.diff.clause_diff import compute_clause_diff


def test_host_allow_list_blocks_ssrf() -> None:
    allowed = ["www.mas.gov.sg", "www.bnm.gov.my"]
    assert is_host_allowed("https://www.mas.gov.sg/regulation/notices/notice-626", allowed) is True
    assert is_host_allowed("https://www.bnm.gov.my/policy-documents", allowed) is True
    assert is_host_allowed("http://169.254.169.254/latest/meta-data/", allowed) is False
    assert is_host_allowed("https://evil.example/fake", allowed) is False


def test_snapshot_crawl_and_clause_level_diff(
    tmp_path: Path, repo_root: Path, app_config: AppConfig
) -> None:
    crawler = RegCrawler(
        app_config.crawler,
        cache_dir=tmp_path / "cache",
        snapshots_dir=repo_root / "data" / "reg_snapshots",
    )
    v1_by_id = {d.doc_id: d for d in crawler.collect_snapshots("v1")}
    v2_by_id = {d.doc_id: d for d in crawler.collect_snapshots("v2")}

    assert "MAS-626" in v1_by_id and "MAS-626" in v2_by_id
    kind_626, diffs_626 = compute_clause_diff(v1_by_id["MAS-626"], v2_by_id["MAS-626"])
    assert kind_626 == "changed"
    ops = {d.clause_id: d.operation for d in diffs_626}
    assert ops["1.1"] == "modified"
    assert ops["1.4"] == "added"

    kind_658, diffs_658 = compute_clause_diff(v1_by_id["MAS-658"], v2_by_id["MAS-658"])
    assert kind_658 == "unchanged"
    assert diffs_658 == []

    with pytest.raises(ValueError, match="allow-list"):
        crawler.fetch_live_url("BAD", "MAS", "notice", "Bad", "https://evil.example/x.pdf")
