from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Run(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "runs"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    user_request: Mapped[str] = mapped_column(Text, nullable=False)
    # List of {upload_id, filename, content_type, size_bytes} dicts
    attachments: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="created"
    )  # created | planning | plan_review | task_assignment | agent_execution | review | decision_pending | approved | memory_commit | completed | paused_by_human | interrupted | cancelled | failed
    current_phase: Mapped[str | None] = mapped_column(String(64))
    state_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Final synthesized answer produced by the supervisor after all workers complete
    final_output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(nullable=False, default=0)

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="runs")
    tasks: Mapped[list["Task"]] = relationship(
        "Task", back_populates="run", cascade="all, delete-orphan"
    )
    events: Mapped[list["RunEvent"]] = relationship(
        "RunEvent", back_populates="run", cascade="all, delete-orphan"
    )
    interrupts: Mapped[list["Interrupt"]] = relationship(
        "Interrupt", back_populates="run", cascade="all, delete-orphan"
    )
    hitl_requests: Mapped[list["HitlRequest"]] = relationship(
        "HitlRequest", back_populates="run"
    )

    def __repr__(self) -> str:
        return f"<Run id={self.id} status={self.status}>"
