from __future__ import annotations

from sqlalchemy import Boolean, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ModelProvider(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "model_providers"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider_type: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # openai | anthropic | gemini | local | openrouter
    base_url: Mapped[str | None] = mapped_column(String(512))
    auth_type: Mapped[str] = mapped_column(String(32), nullable=False, default="api_key")
    secret_ref: Mapped[str] = mapped_column(
        String(255), nullable=False
    )  # env var name or secret manager key
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Resilience policies
    retry_policy: Mapped[dict] = mapped_column(JSON, nullable=False, default=lambda: {
        "max_attempts": 3,
        "initial_backoff_ms": 500,
        "backoff_multiplier": 2.0,
        "max_backoff_ms": 8000,
        "timeout_ms": 30000,
    })
    rate_limit_policy: Mapped[dict] = mapped_column(JSON, nullable=False, default=lambda: {
        "requests_per_minute": 300,
        "tokens_per_minute": 1_000_000,
        "queue_when_limited": True,
    })
    circuit_breaker_policy: Mapped[dict] = mapped_column(JSON, nullable=False, default=lambda: {
        "failure_threshold": 5,
        "cooldown_seconds": 120,
        "half_open_trial_requests": 2,
    })
    fallback_provider_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # Relationships
    models: Mapped[list["Model"]] = relationship(
        "Model", back_populates="provider", cascade="all, delete-orphan"
    )
    health_state: Mapped["ProviderHealthState | None"] = relationship(
        "ProviderHealthState", back_populates="provider", uselist=False
    )
    call_logs: Mapped[list["ProviderCallLog"]] = relationship(
        "ProviderCallLog", back_populates="provider"
    )
    embedding_models: Mapped[list["EmbeddingModel"]] = relationship(
        "EmbeddingModel", back_populates="provider"
    )

    def __repr__(self) -> str:
        return f"<ModelProvider id={self.id} name={self.name!r} type={self.provider_type}>"
