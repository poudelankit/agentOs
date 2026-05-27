from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Agent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "agents"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    authority_level: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # worker | reviewer | super
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("models.id"), nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tools_allowed: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    memory_access_level: Mapped[str] = mapped_column(
        String(32), nullable=False, default="project_relevant"
    )
    output_schema: Mapped[dict | None] = mapped_column(JSON)
    can_make_final_decision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Prompt versioning
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    current_prompt_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_prompt_versions.id", use_alter=True,
                   name="fk_agent_current_prompt_version"),
        nullable=True,
    )
    prompt_hash: Mapped[str | None] = mapped_column(String(128))

    # Relationships
    project: Mapped["Project"] = relationship(
        "Project", back_populates="agents", foreign_keys=[project_id]
    )
    model: Mapped["Model"] = relationship("Model", back_populates="agents")
    prompt_versions: Mapped[list["AgentPromptVersion"]] = relationship(
        "AgentPromptVersion",
        back_populates="agent",
        foreign_keys="AgentPromptVersion.agent_id",
        cascade="all, delete-orphan",
    )
    tasks: Mapped[list["Task"]] = relationship("Task", back_populates="assigned_agent")
    outputs: Mapped[list["AgentOutput"]] = relationship("AgentOutput", back_populates="agent")

    def __repr__(self) -> str:
        return f"<Agent id={self.id} name={self.name!r} authority={self.authority_level}>"
