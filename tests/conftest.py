"""Shared pytest fixtures for Regulatory Change Monitor tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from rcm.config import AppConfig, load_app_config
from rcm.rag.embeddings import LocalHashEmbedder
from rcm.rag.ingest import load_policy_directory
from rcm.rag.store import LocalVectorStore


@pytest.fixture()
def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


@pytest.fixture()
def app_config(repo_root: Path) -> AppConfig:
    return load_app_config(repo_root)


@pytest.fixture()
def seeded_store(repo_root: Path, app_config: AppConfig) -> LocalVectorStore:
    embedder = LocalHashEmbedder(dim=app_config.rag.embedding_dim)
    store = LocalVectorStore(embedder=embedder)
    store.upsert(load_policy_directory(repo_root / "data" / "internal_policies", embedder))
    return store
