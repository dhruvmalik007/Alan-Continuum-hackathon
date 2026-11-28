"""The notification ledger: what was sent to whom and how it went, as codes and references.

No table here stores message text, a transcript or health data. Failures are recorded as short
codes (`last_error_code`, `error_code`, `outcome`), never as the provider's error message, which
can quote what was sent.
"""

from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.intake import utcnow
from app.models.types import JsonColumn


class NotificationDelivery(Base):
    """One intended notification. `dedupe_key` makes enqueueing it twice a no-op."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'skipped_unauthorized', "
            "'invalidated', 'delivery_unknown')",
            name="status",
        ),
    )

    delivery_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(Text, unique=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    contact_id: Mapped[str] = mapped_column(ForeignKey("contacts.contact_id"))
    channel: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(40))
    message_ref: Mapped[str | None] = mapped_column(String(64))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DeliveryAttempt(Base):
    __tablename__ = "delivery_attempts"
    __table_args__ = (
        UniqueConstraint("delivery_id", "attempt_no", name="uq_delivery_attempts_delivery_attempt"),
    )

    attempt_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    delivery_id: Mapped[str] = mapped_column(ForeignKey("notification_deliveries.delivery_id"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(40))
    error_code: Mapped[str | None] = mapped_column(String(40))


class CheckinInstance(Base):
    """The daily check-in of a member, once per local day. `incident` holds operational facts
    only (for example that nobody answered), never what the member said."""

    __tablename__ = "checkin_instances"
    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'accepted', 'failed', 'invalidated')", name="status"
        ),
        CheckConstraint("reply_choice IN ('ok', 'contact_me')", name="reply_choice"),
        UniqueConstraint("member_ref", "local_date", name="uq_checkin_instances_member_local_date"),
    )

    checkin_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    local_date: Mapped[date] = mapped_column(Date)
    checkin_time_local: Mapped[time] = mapped_column(Time)
    status: Mapped[str] = mapped_column(String(20), default="planned")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_choice: Mapped[str | None] = mapped_column(String(10))
    reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    incident: Mapped[dict[str, Any] | None] = mapped_column(JsonColumn)


Index(
    "ix_notification_deliveries_member_ref_status",
    NotificationDelivery.member_ref,
    NotificationDelivery.status,
)
Index(
    "ix_notification_deliveries_status_created_at",
    NotificationDelivery.status,
    NotificationDelivery.created_at,
)
