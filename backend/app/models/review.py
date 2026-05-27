from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, JSON, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Review(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "reviews"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    output_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_outputs.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agents.id"), nullable=True
    )
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    review_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="quality_review"
    )  # quality_review|scope_review|security_review|source_review|schema_review|cost_review
    verdict: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # approved | needs_revision | rejected
    score: Mapped[float | None] = mapped_column(Numeric(4, 3))
    issues: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    required_changes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(Text)

    # Relationships
    task: Mapped["Task"] = relationship("Task", back_populates="reviews")
    output: Mapped["AgentOutput"] = relationship("AgentOutput", back_populates="reviews")

    def __repr__(self) -> str:
        return f"<Review id={self.id} verdict={self.verdict}>"
