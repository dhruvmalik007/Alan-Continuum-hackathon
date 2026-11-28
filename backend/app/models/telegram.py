"""Invitation metadata. Raw tokens are never persisted or logged."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.intake import AuditTimestamps


class TelegramInvitation(AuditTimestamps, Base):
    __tablename__ = "telegram_invitations"

    invitation_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    contact_role: Mapped[str] = mapped_column(String(20), default="family_member")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by_chat_id: Mapped[int | None] = mapped_column(BigInteger)


Index(
    "uq_telegram_invitations_outstanding_member_role",
    TelegramInvitation.member_ref,
    TelegramInvitation.contact_role,
    unique=True,
    postgresql_where=TelegramInvitation.used_at.is_(None),
    sqlite_where=TelegramInvitation.used_at.is_(None),
)
Index(
    "ix_telegram_invitations_member_ref_contact_role",
    TelegramInvitation.member_ref,
    TelegramInvitation.contact_role,
)
