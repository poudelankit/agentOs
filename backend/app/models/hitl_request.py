from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class HitlRequest(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "hitl_requests"
    __table_args__ = (
        Index("idx_hitl_requests_status_expires", "status", "expires_at"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id"), nullable=True)
    interrupt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("interrupts.id"), nullable=True
    )

    request_type: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # approval|context|budget|tool_permission|security_review
    requested_by_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # agent | service | human_user
    requested_by_id: Mapped[str] = mapped_column(String(255), nullable=False)
    assigned_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending"
    )  # pending | approved | rejected | expired | escalated
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    context_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    # SLA
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    timeout_action: Mapped[str] = mapped_column(
        String(64), nullable=False, default="escalate_to_owner"
    )

    # Resolution
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    # Relationships
    run: Mapped["Run"] = relationship("Run", back_populates="hitl_requests")

    def __repr__(self) -> str:
        return f"<HitlRequest id={self.id} type={self.request_type} status={self.status}>"
