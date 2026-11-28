from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.types import JsonColumn, SyntheticFlag


class Member(SyntheticFlag, Base):
    """A pseudonymous patient. No clinical history."""

    __tablename__ = "members"

    member_ref: Mapped[str] = mapped_column(String(12), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String(80))
    birth_date: Mapped[date | None] = mapped_column(Date)
    birth_year: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Profile(Base):
    """What the patient chose to save. Replaced as a whole, never merged."""

    __tablename__ = "profiles"

    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JsonColumn)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
