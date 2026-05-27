from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Index, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

try:
    from pgvector.sqlalchemy import Vector
    PGVECTOR_AVAILABLE = True
except ImportError:
    Vector = None
    PGVECTOR_AVAILABLE = False


class VectorMemory(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "vector_memory"
    __table_args__ = (
        Index("idx_vector_memory_project_status", "project_id", "memory_status"),
        Index("idx_vector_memory_source", "source_type", "source_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id"), nullable=True)
    memory_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("memory_items.id"), nullable=True
    )
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[str] = mapped_column(String(255), nullable=False)
    memory_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="draft"
    )  # draft | official | archived
    title: Mapped[str | None] = mapped_column(String(512))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    embedding_model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("embedding_models.id"), nullable=False
    )
    # embedding column created manually in migration with correct dimension
    metadata_: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)

    # Relationships
    memory_item: Mapped["MemoryItem | None"] = relationship(
        "MemoryItem", back_populates="vector_entry"
    )
    embedding_model: Mapped["EmbeddingModel"] = relationship(
        "EmbeddingModel", back_populates="vector_memories"
    )

    def __repr__(self) -> str:
        return f"<VectorMemory id={self.id} status={self.memory_status}>"
