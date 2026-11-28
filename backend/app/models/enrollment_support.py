"""Contact natural keys used by profile replacement."""

from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Time,
    UniqueConstraint,
    column,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.intake import AuditTimestamps
from app.models.types import JsonColumn, SyntheticFlag


class Contact(SyntheticFlag, AuditTimestamps, Base):
    """A relative or caregiver of a member.

    The phone number and relationship are optional: a relative who joins through a Telegram
    invitation is known by chat before anyone learns a number. The profile write still requires
    both (see `views/profile.py`), so only the Telegram path produces such a row.
    """

    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint("member_ref", "role"),
        CheckConstraint("role IN ('family_member', 'caregiver')", name="role"),
        # regexp_match is `~` on PostgreSQL and REGEXP, which SQLAlchemy registers, on SQLite.
        # `[+]` rather than `\+`: SQLAlchemy renders a backslash in a literal as `\\`, which
        # PostgreSQL would read as an escaped backslash, not as an escaped plus sign.
        CheckConstraint(
            column("phone_e164").regexp_match("^[+][1-9][0-9]{6,14}$"), name="phone_e164"
        ),
    )

    contact_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    role: Mapped[str] = mapped_column(String(20))
    full_name: Mapped[str] = mapped_column(String(80))
    relationship: Mapped[str | None] = mapped_column(String(80))
    # A lookup key, not an identity: one caregiver may follow several patients with the
    # same phone/chat, so it is indexed but never unique (migration 0010).
    phone_e164: Mapped[str | None] = mapped_column(String(16), index=True)
    uses_telegram: Mapped[bool] = mapped_column(Boolean, default=False)
    sharing_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    sharing_scope: Mapped[list[str]] = mapped_column(JsonColumn, default=list)
    recipient_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    opted_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bot_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CheckinInstance(AuditTimestamps, Base):
    __tablename__ = "checkin_instances"
    __table_args__ = (
        UniqueConstraint("member_ref", "local_date"),
        CheckConstraint(
            "status IN ('planned', 'accepted', 'failed', 'invalidated')", name="status"
        ),
        CheckConstraint("reply_choice IN ('ok', 'contact_me')", name="reply_choice"),
    )

    checkin_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    local_date: Mapped[date] = mapped_column(Date)
    checkin_time_local: Mapped[time] = mapped_column(Time)
    status: Mapped[str] = mapped_column(String(20), default="planned")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_choice: Mapped[str | None] = mapped_column(String(12))
    reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Operational facts only (for example that nobody answered), never what the member said.
    incident: Mapped[dict[str, Any] | None] = mapped_column(JsonColumn)


class NotificationDelivery(AuditTimestamps, Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'skipped_unauthorized', "
            "'invalidated', 'delivery_unknown')",
            name="status",
        ),
    )

    delivery_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(255), unique=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"), index=True)
    contact_id: Mapped[str | None] = mapped_column(
        ForeignKey("contacts.contact_id", ondelete="SET NULL")
    )
    channel: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(25), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    message_ref: Mapped[str | None] = mapped_column(String(255))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Medication(AuditTimestamps, Base):
    __tablename__ = "medications"
    __table_args__ = (CheckConstraint("synthetic", name="synthetic_only"),)

    medicine_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    generic_name: Mapped[str] = mapped_column(String(80))
    strength_text: Mapped[str] = mapped_column(String(80))
    synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False)


class MedicationOrder(AuditTimestamps, Base):
    __tablename__ = "medication_orders"
    __table_args__ = (
        CheckConstraint("frequency_type IN ('scheduled', 'as_needed')", name="frequency_type"),
        CheckConstraint(
            "verification_status IN ('verified', 'needs_verification', 'conflicting')",
            name="verification_status",
        ),
    )

    order_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    medicine_id: Mapped[str] = mapped_column(ForeignKey("medications.medicine_id"))
    frequency_type: Mapped[str] = mapped_column(String(12))
    times_per_day: Mapped[int | None] = mapped_column(Integer)
    quantity_value: Mapped[float] = mapped_column(Float)
    quantity_unit: Mapped[str] = mapped_column(String(80))
    verification_status: Mapped[str] = mapped_column(String(20), default="needs_verification")
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MedicationOrderTime(Base):
    __tablename__ = "medication_order_times"

    order_id: Mapped[str] = mapped_column(
        ForeignKey("medication_orders.order_id"), primary_key=True
    )
    local_time: Mapped[time] = mapped_column(Time, primary_key=True)
