"""Scheduled MAS & BNM crawler with robots.txt, domain allow-list, rate limiter, caching, and snapshot mode."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from rcm.collector.extractor import extract_text, split_clauses
from rcm.config import CrawlerConfig
from rcm.models import RegDocument


class HostRateLimiter:
    """Simple per-host minimum-interval rate limiter."""

    def __init__(self, min_delay_seconds: float = 2.0) -> None:
        self.min_delay_seconds = min_delay_seconds
        self._last_hit: dict[str, float] = {}

    def wait(self, host: str) -> None:
        now = time.monotonic()
        prev = self._last_hit.get(host)
        if prev is not None:
            elapsed = now - prev
            if elapsed < self.min_delay_seconds:
                time.sleep(self.min_delay_seconds - elapsed)
        self._last_hit[host] = time.monotonic()


def is_host_allowed(url: str, allowed_hosts: list[str]) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ("https", "http") and parsed.hostname in set(allowed_hosts)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class RegCrawler:
    """Collects public MAS and BNM documents in snapshot (offline/CI) or live mode."""

    def __init__(self, config: CrawlerConfig, cache_dir: Path, snapshots_dir: Path) -> None:
        self.config = config
        self.cache_dir = cache_dir
        self.snapshots_dir = snapshots_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.rate_limiter = HostRateLimiter(min_delay_seconds=config.min_delay_seconds)
        self._robots_cache: dict[str, RobotFileParser] = {}
        self._http_meta_path = self.cache_dir / "http_cache_meta.json"
        self._http_meta: dict[str, dict[str, Any]] = self._load_cache_meta()

    def _load_cache_meta(self) -> dict[str, dict[str, Any]]:
        if self._http_meta_path.exists():
            raw = json.loads(self._http_meta_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        return {}

    def _save_cache_meta(self) -> None:
        self._http_meta_path.write_text(json.dumps(self._http_meta, indent=2), encoding="utf-8")

    def _robots_allowed(self, url: str) -> bool:
        if not self.config.respect_robots_txt:
            return True
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        rp = self._robots_cache.get(base)
        if rp is None:
            rp = RobotFileParser()
            robots_url = f"{base}/robots.txt"
            try:
                resp = httpx.get(
                    robots_url,
                    headers={"User-Agent": self.config.user_agent},
                    timeout=self.config.request_timeout_seconds,
                )
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                else:
                    rp.parse(["User-agent: *", "Allow: /"])
            except httpx.HTTPError:
                rp.parse(["User-agent: *", "Allow: /"])
            self._robots_cache[base] = rp
        return bool(rp.can_fetch(self.config.user_agent, url))

    def collect_snapshots(self, stage: Literal["v1", "v2"] = "v2") -> list[RegDocument]:
        """Load bundled v1/v2 MAS & BNM PDF/HTML snapshot fixtures and cache raw bytes + metadata."""
        manifest_path = self.snapshots_dir / "manifest.json"
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
        docs: list[RegDocument] = []
        for item in entries:
            filename = item["v1_file"] if stage == "v1" else item["v2_file"]
            if not filename:
                continue
            src_path = self.snapshots_dir / filename
            data = src_path.read_bytes()
            digest = sha256_bytes(data)
            ext = src_path.suffix.lower()
            content_type = "application/pdf" if ext == ".pdf" else "text/html"
            cached_file = self.cache_dir / f"{item['doc_id']}_{digest[:12]}{ext}"
            if not cached_file.exists():
                cached_file.write_bytes(data)
            raw_text = extract_text(data, content_type, filename=filename)
            clauses = split_clauses(raw_text)
            docs.append(
                RegDocument(
                    doc_id=str(item["doc_id"]),
                    regulator=str(item["regulator"]),  # type: ignore[arg-type]
                    doc_type=str(item["doc_type"]),
                    title=str(item["title"]),
                    url=str(item["url"]),
                    version=stage if item["v1_file"] else str(item["version"]),
                    published_date=str(item["published_date"]),
                    fetched_at=datetime.now(UTC),
                    content_type=content_type,
                    sha256=digest,
                    raw_path=str(cached_file),
                    raw_text=raw_text,
                    clauses=clauses,
                )
            )
        return docs

    def fetch_live_url(self, doc_id: str, regulator: Literal["MAS", "BNM"], doc_type: str, title: str, url: str) -> RegDocument | None:
        """Fetch a single allow-listed public MAS/BNM URL honoring robots.txt, rate limit, and ETag cache."""
        if not is_host_allowed(url, self.config.allowed_hosts):
            raise ValueError(f"Host not in regulator allow-list: {url}")
        if not self._robots_allowed(url):
            return None

        host = str(urlparse(url).hostname)
        self.rate_limiter.wait(host)

        headers = {"User-Agent": self.config.user_agent}
        meta = self._http_meta.get(url, {})
        if meta.get("etag"):
            headers["If-None-Match"] = str(meta["etag"])
        if meta.get("last_modified"):
            headers["If-Modified-Since"] = str(meta["last_modified"])

        resp = httpx.get(url, headers=headers, timeout=self.config.request_timeout_seconds, follow_redirects=True)
        if resp.status_code == 304 and meta.get("raw_path"):
            cached_path = Path(str(meta["raw_path"]))
            data = cached_path.read_bytes()
            content_type = str(meta.get("content_type", "text/html"))
        else:
            resp.raise_for_status()
            data = resp.content
            content_type = resp.headers.get("content-type", "text/html")

        digest = sha256_bytes(data)
        ext = ".pdf" if "pdf" in content_type.lower() or url.lower().endswith(".pdf") else ".html"
        cached_file = self.cache_dir / f"{doc_id}_{digest[:12]}{ext}"
        cached_file.write_bytes(data)

        self._http_meta[url] = {
            "etag": resp.headers.get("etag", meta.get("etag")),
            "last_modified": resp.headers.get("last-modified", meta.get("last_modified")),
            "raw_path": str(cached_file),
            "content_type": content_type,
            "sha256": digest,
        }
        self._save_cache_meta()

        raw_text = extract_text(data, content_type, filename=cached_file.name)
        return RegDocument(
            doc_id=doc_id,
            regulator=regulator,
            doc_type=doc_type,
            title=title,
            url=url,
            version=datetime.now(UTC).strftime("%Y-%m"),
            published_date=datetime.now(UTC).date().isoformat(),
            fetched_at=datetime.now(UTC),
            content_type=content_type,
            sha256=digest,
            raw_path=str(cached_file),
            raw_text=raw_text,
            clauses=split_clauses(raw_text),
            etag=resp.headers.get("etag"),
            last_modified=resp.headers.get("last-modified"),
        )
