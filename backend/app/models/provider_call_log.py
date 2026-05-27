from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ProviderCallLog(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "provider_call_logs"
    __table_args__ = (
        Index("idx_provider_call_logs_project_created", "project_id", "created_at"),
        Index("idx_provider_call_logs_provider_status", "provider_id", "status"),
    )

    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id"), nullable=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id"), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id"), nullable=True)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id"), nullable=True)
    provider_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_providers.id"), nullable=False
    )
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("models.id"), nullable=True)

    status: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # success | failed | retried | fallback_used | circuit_open
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost: Mapped[float | None] = mapped_column(Numeric(10, 6))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)

    # Relationships
    provider: Mapped["ModelProvider"] = relationship("ModelProvider", back_populates="call_logs")

    def __repr__(self) -> str:
        return f"<ProviderCallLog id={self.id} provider={self.provider_id} status={self.status}>"
