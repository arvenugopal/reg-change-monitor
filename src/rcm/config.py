"""Configuration loader for Regulatory Change Monitor."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in (here, *here.parents):
        if (parent / "config" / "settings.yaml").exists():
            return parent
    return Path.cwd()


class CrawlerConfig(BaseModel):
    default_mode: str = "snapshot"
    respect_robots_txt: bool = True
    min_delay_seconds: float = 2.0
    request_timeout_seconds: float = 15.0
    user_agent: str = "RegChangeMonitorRefBot/0.1"
    allowed_hosts: list[str] = Field(default_factory=lambda: ["www.mas.gov.sg", "www.bnm.gov.my"])


class RagConfig(BaseModel):
    top_k: int = 3
    min_similarity: float = 0.20
    embedding_dim: int = 384


class LlmConfig(BaseModel):
    default_mode: str = "mock"
    bedrock_region: str = "ap-southeast-1"
    bedrock_model_id: str = "anthropic.claude-3-5-sonnet-20241022-v2:0"
    bedrock_guardrail_id: str = ""
    bedrock_guardrail_version: str = "DRAFT"


class JiraMockConfig(BaseModel):
    project_key: str = "REGCOMP"
    base_url: str = "https://jira-mock.internal.example"


class DigestConfig(BaseModel):
    sender: str = "reg-monitor@finbank.example"
    recipients: list[str] = Field(default_factory=lambda: ["chief-compliance@finbank.example"])


class AppConfig(BaseModel):
    crawler: CrawlerConfig = Field(default_factory=CrawlerConfig)
    rag: RagConfig = Field(default_factory=RagConfig)
    llm: LlmConfig = Field(default_factory=LlmConfig)
    jira_mock: JiraMockConfig = Field(default_factory=JiraMockConfig)
    digest: DigestConfig = Field(default_factory=DigestConfig)
    repo_root: Path = Field(default_factory=find_repo_root)


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RCM_", extra="ignore")

    llm_mode: str | None = None
    crawler_mode: str | None = None
    database_url: str = "sqlite:///./rcm_local.db"
    vector_backend: str = "local"  # "local" | "pgvector"
    cache_dir: str = "./cache"
    outbox_dir: str = "./outbox"
    bedrock_region: str | None = None
    bedrock_model_id: str | None = None
    bedrock_guardrail_id: str | None = None
    bedrock_guardrail_version: str | None = None


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if isinstance(data, dict) else {}


def load_app_config(root: Path | None = None) -> AppConfig:
    repo_root = root or find_repo_root()
    raw = load_yaml(repo_root / "config" / "settings.yaml")
    cfg = AppConfig.model_validate(raw)
    cfg.repo_root = repo_root
    return cfg


def load_eval_thresholds(root: Path | None = None) -> dict[str, float]:
    repo_root = root or find_repo_root()
    raw = load_yaml(repo_root / "config" / "eval_thresholds.yaml")
    return {k: float(v) for k, v in raw.items()}


def load_env_settings() -> EnvSettings:
    return EnvSettings()
