from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Decision(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "decisions"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id"), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id"), nullable=True)
    output_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_outputs.id"), nullable=True
    )
    decider_type: Mapped[str] = mapped_column(String(32), nullable=False)  # human | agent | service
    decider_id: Mapped[str] = mapped_column(String(255), nullable=False)
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="approved"
    )  # approved | overridden | superseded
    override_of_decision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("decisions.id"), nullable=True
    )
    changes_to_official_memory: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="decisions")

    def __repr__(self) -> str:
        return f"<Decision id={self.id} status={self.status}>"
