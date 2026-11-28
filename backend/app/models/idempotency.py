from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.types import JsonColumn


class IdempotencyKey(Base):
    """The first response to a write, replayed for 24 h."""

    __tablename__ = "idempotency_keys"

    # Keys are scoped to a member: nobody can replay another member's response.
    member_ref: Mapped[str] = mapped_column(String(12), primary_key=True)
    key: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, Any]] = mapped_column(JsonColumn)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
