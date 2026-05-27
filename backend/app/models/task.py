from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Task(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "tasks"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    parent_task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tasks.id"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    assigned_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agents.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="pending"
    )  # pending|assigned|running|output_ready|under_review|needs_revision|approved|rejected|superseded
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    sequence_order: Mapped[int] = mapped_column(nullable=False, default=0)

    input_context: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    constraints: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    acceptance_criteria: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    expected_output_schema: Mapped[dict | None] = mapped_column(JSON)

    # HITL SLA
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    timeout_action: Mapped[str | None] = mapped_column(String(64))
    timeout_policy: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    escalated_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    timed_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Relationships
    run: Mapped["Run"] = relationship("Run", back_populates="tasks")
    assigned_agent: Mapped["Agent | None"] = relationship("Agent", back_populates="tasks")
    outputs: Mapped[list["AgentOutput"]] = relationship("AgentOutput", back_populates="task")
    reviews: Mapped[list["Review"]] = relationship("Review", back_populates="task")
    subtasks: Mapped[list["Task"]] = relationship("Task", back_populates="parent_task")
    parent_task: Mapped["Task | None"] = relationship(
        "Task", back_populates="subtasks", remote_side="Task.id"
    )

    def __repr__(self) -> str:
        return f"<Task id={self.id} title={self.title!r} status={self.status}>"
