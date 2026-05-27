from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Interrupt(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "interrupts"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    interrupt_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="new_context"
    )  # new_context | model_change | scope_change | priority_change | emergency_stop
    message: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending"
    )  # pending | processing | resolved | timed_out
    requires_replan: Mapped[bool] = mapped_column(nullable=False, default=False)
    impact_analysis: Mapped[dict | None] = mapped_column(JSON)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # HITL SLA
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    timeout_action: Mapped[str | None] = mapped_column(String(64))
    escalation_target_type: Mapped[str | None] = mapped_column(String(32))
    escalation_target_id: Mapped[str | None] = mapped_column(String(255))
    timed_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Relationships
    run: Mapped["Run"] = relationship("Run", back_populates="interrupts")

    def __repr__(self) -> str:
        return f"<Interrupt id={self.id} type={self.interrupt_type} status={self.status}>"
