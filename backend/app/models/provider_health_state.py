from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.mixins import TimestampMixin


class ProviderHealthState(Base, TimestampMixin):
    __tablename__ = "provider_health_states"

    provider_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_providers.id", ondelete="CASCADE"), primary_key=True
    )
    circuit_state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="closed"
    )  # closed | open | half_open
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(64))

    # Relationships
    provider: Mapped["ModelProvider"] = relationship(
        "ModelProvider", back_populates="health_state"
    )

    def __repr__(self) -> str:
        return f"<ProviderHealthState provider={self.provider_id} circuit={self.circuit_state}>"
