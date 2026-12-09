"""Structured, environment-based configuration.

Values come from environment variables (prefix ``ETHICLENS_``) and an optional
``.env`` file at the repository root. Secrets are never hard-coded here.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ETHICLENS_",
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "EthicLens"
    environment: Literal["development", "test", "production"] = "development"
    # "host" = backend in project venv on the host (F1 default, can reach localhost Ollama).
    # "container" = portable backend container; loopback AI URLs are rejected there.
    runtime: Literal["host", "container"] = "host"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:5173", "http://localhost:5173"]
    )

    # Database (EthicLens-owned PostgreSQL + pgvector; never the LabOps instance)
    db_host: str = "127.0.0.1"
    db_port: int = 55432
    db_name: str = "ethiclens"
    db_user: str = "ethiclens"
    db_password: SecretStr = SecretStr("")
    db_connect_timeout_s: int = 3

    # AI provider (provider-independent; "ollama" or "disabled")
    ai_provider: Literal["ollama", "disabled"] = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ai_model: str = "qwen3:8b"
    ai_health_timeout_s: float = 3.0
    ai_request_timeout_s: float = 120.0
    ai_num_ctx: int = 4096
    ai_temperature: float = 0.0
    ai_max_tokens: int = 512

    # Development mail (Mailpit)
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_timeout_s: float = 5.0
    mail_from: str = "no-reply@ethiclens.local"
    mailpit_api_url: str = "http://127.0.0.1:8025"

    @property
    def database_url(self) -> str:
        from sqlalchemy.engine import URL

        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value() or None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        ).render_as_string(hide_password=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
