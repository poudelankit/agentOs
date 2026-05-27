from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class AgentPromptVersion(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "agent_prompt_versions"
    __table_args__ = (UniqueConstraint("agent_id", "version"),)

    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    tools_allowed: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    memory_access_level: Mapped[str] = mapped_column(String(32), nullable=False, default="project_relevant")
    output_schema: Mapped[dict | None] = mapped_column(JSON)
    prompt_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    change_reason: Mapped[str | None] = mapped_column(Text)

    # Relationships
    agent: Mapped["Agent"] = relationship(
        "Agent", back_populates="prompt_versions", foreign_keys=[agent_id]
    )

    def __repr__(self) -> str:
        return f"<AgentPromptVersion agent={self.agent_id} v={self.version}>"
