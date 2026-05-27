from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Model(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "models"

    provider_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_providers.id"), nullable=False
    )
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255))
    context_window: Mapped[int | None] = mapped_column(Integer)
    capabilities: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cost_profile: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Relationships
    provider: Mapped["ModelProvider"] = relationship("ModelProvider", back_populates="models")
    agents: Mapped[list["Agent"]] = relationship("Agent", back_populates="model")

    def __repr__(self) -> str:
        return f"<Model id={self.id} name={self.model_name!r}>"
