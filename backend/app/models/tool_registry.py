from __future__ import annotations

from sqlalchemy import Boolean, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ToolRegistry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "tool_registry"

    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    input_schema: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_schema: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    permission_level: Mapped[str] = mapped_column(
        String(32), nullable=False, default="safe_read"
    )  # safe_read|restricted_read|safe_write|restricted_write|external_action|high_risk
    requires_human_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allowed_authority_levels: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    tool_class: Mapped[str | None] = mapped_column(String(255))  # Python import path
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    def __repr__(self) -> str:
        return f"<ToolRegistry name={self.name!r} level={self.permission_level}>"
