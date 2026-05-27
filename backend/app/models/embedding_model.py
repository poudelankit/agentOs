from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class EmbeddingModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "embedding_models"
    __table_args__ = (UniqueConstraint("provider_id", "model_name"),)

    provider_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_providers.id"), nullable=False
    )
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    dimension: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_metric: Mapped[str] = mapped_column(String(32), nullable=False, default="cosine")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Relationships
    provider: Mapped["ModelProvider"] = relationship("ModelProvider", back_populates="embedding_models")
    vector_memories: Mapped[list["VectorMemory"]] = relationship(
        "VectorMemory", back_populates="embedding_model"
    )

    def __repr__(self) -> str:
        return f"<EmbeddingModel id={self.id} model={self.model_name} dim={self.dimension}>"
