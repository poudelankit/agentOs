from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Integer, JSON, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class AgentOutput(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "agent_outputs"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id"), nullable=False)

    output: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="draft"
    )  # draft | approved | rejected | superseded
    deviation_flags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # Reproducibility snapshot
    agent_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    agent_prompt_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_prompt_versions.id"), nullable=True
    )
    model_provider_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_providers.id"), nullable=True
    )
    model_id_used: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("models.id"), nullable=True)
    model_name_used: Mapped[str | None] = mapped_column(String(255))
    system_prompt_hash: Mapped[str | None] = mapped_column(String(128))
    context_pack_hash: Mapped[str | None] = mapped_column(String(128))
    output_schema_version: Mapped[str | None] = mapped_column(String(64))
    raw_response_ref: Mapped[str | None] = mapped_column(String(512))

    # Relationships
    task: Mapped["Task"] = relationship("Task", back_populates="outputs")
    agent: Mapped["Agent"] = relationship("Agent", back_populates="outputs")
    reviews: Mapped[list["Review"]] = relationship("Review", back_populates="output")

    def __repr__(self) -> str:
        return f"<AgentOutput id={self.id} task={self.task_id} status={self.status}>"
