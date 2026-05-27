from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class MemoryItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "memory_items"

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # decision | task_output | interrupt | user_note
    source_id: Mapped[str] = mapped_column(String(255), nullable=False)
    memory_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="draft"
    )  # draft | official | archived
    title: Mapped[str | None] = mapped_column(String(512))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="memory_items")
    vector_entry: Mapped["VectorMemory | None"] = relationship(
        "VectorMemory", back_populates="memory_item", uselist=False
    )

    def __repr__(self) -> str:
        return f"<MemoryItem id={self.id} status={self.memory_status}>"
