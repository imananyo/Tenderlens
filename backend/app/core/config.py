from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "Tenderlens" / "data"
    return Path.home() / ".tenderlens" / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_prefix="", extra="ignore")

    app_name: str = "Tenderlens"
    environment: str = "development"  # development | test | production
    data_dir: Path = _default_data_dir()
    database_url: str = ""  # empty -> sqlite in data_dir
    redis_url: str = ""
    task_backend: str = "inline"  # inline | celery
    secret_key: str = "dev-only-change-me-tenderlens-secret"
    access_token_minutes: int = 60
    refresh_token_days: int = 14
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3100,http://127.0.0.1:3100"

    # AI
    llm_provider: str = "auto"  # auto | ollama | anthropic | mock | none
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_embed_model: str = "nomic-embed-text"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    embeddings_provider: str = "auto"  # auto | ollama | hash
    llm_timeout_seconds: int = 240

    # Documents
    max_upload_mb: int = 40
    tesseract_cmd: str = ""

    # Email
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "alerts@tenderlens.local"

    # Scheduler
    scheduler_enabled: bool = True
    daily_alert_hour_ist: int = 9

    # Plans: false = single-owner install, no quotas for anyone. Platform admins are never limited.
    enforce_plan_limits: bool = True

    # Seed
    seed_demo_data: bool = False  # demo records are for tests/dev only; production shows real data

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'tenderlens.db').as_posix()}"

    @property
    def uploads_dir(self) -> Path:
        p = self.data_dir / "uploads"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def outbox_dir(self) -> Path:
        p = self.data_dir / "outbox"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def exports_dir(self) -> Path:
        p = self.data_dir / "exports"
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
