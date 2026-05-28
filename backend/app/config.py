"""
AgentOS Configuration
Centralised settings loaded from environment / .env file.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ─── App ────────────────────────────────────────────────────────────────
    APP_NAME: str = "AgentOS"
    APP_ENV: Literal["development", "staging", "production"] = "development"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    SECRET_KEY: str = Field(..., description="HS256 JWT signing key — generate with: openssl rand -hex 32")
    BACKEND_CORS_ORIGINS: list[str] = ["http://localhost:3000"]

    # ─── Database ───────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://agentos:agentos@localhost:5432/agentos"
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 10
    DATABASE_ECHO: bool = False

    # ─── Redis ──────────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # ─── Auth ───────────────────────────────────────────────────────────────
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24h
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    JWT_ALGORITHM: str = "HS256"

    # ─── Provider API Keys (resolved from secret manager in prod) ──────────
    OPENAI_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    GEMINI_API_KEY: str | None = None

    # ─── Tool API Keys ───────────────────────────────────────────────────────
    # Optional — tools fall back to free alternatives when not set.
    TAVILY_API_KEY: str | None = None   # web_search: Tavily (better quality than DDG)

    # ─── Object Storage ─────────────────────────────────────────────────────
    STORAGE_BACKEND: Literal["local", "s3", "azure"] = "local"
    STORAGE_LOCAL_PATH: str = "/tmp/agentos-storage"   # bind-mounted from host in docker-compose
    AWS_BUCKET: str | None = None
    AWS_REGION: str | None = None
    AZURE_CONTAINER: str | None = None

    # ─── Observability ──────────────────────────────────────────────────────
    OTEL_ENABLED: bool = False
    OTEL_ENDPOINT: str = "http://localhost:4317"
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: Literal["json", "text"] = "json"

    # ─── Webhook ────────────────────────────────────────────────────────────
    WEBHOOK_MAX_RETRIES: int = 5
    WEBHOOK_SIGNING_SECRET: str | None = None

    # ─── Pagination ─────────────────────────────────────────────────────────
    DEFAULT_PAGE_SIZE: int = 50
    MAX_PAGE_SIZE: int = 200

    # ─── HITL ───────────────────────────────────────────────────────────────
    DEFAULT_HITL_TIMEOUT_MINUTES: int = 1440  # 24h

    # ─── Vector ─────────────────────────────────────────────────────────────
    DEFAULT_EMBEDDING_DIMENSION: int = 1536
    VECTOR_SEARCH_LIMIT: int = 8

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors(cls, v: str | list) -> list:
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def sync_database_url(self) -> str:
        return self.DATABASE_URL.replace("+asyncpg", "").replace("+aiosqlite", "")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
