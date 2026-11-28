"""The notification ledger (attempts and indexes; the delivery table itself is in
`enrollment_support`): what was sent to whom and how it went, as codes and references.

No table here stores message text, a transcript or health data. Failures are recorded as short
codes (`last_error_code`, `error_code`, `outcome`), never as the provider's error message, which
can quote what was sent.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enrollment_support import NotificationDelivery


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
