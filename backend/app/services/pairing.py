"""Single-use relative invitations; no Telegram network call is needed to issue one."""

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import Row, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.member import Member
from app.models.telegram import TelegramInvitation
from app.views.pairing import PairingView


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id(now: datetime) -> str:
    # ULID: 48-bit millisecond timestamp followed by 80 random bits, Crockford base32.
    value = (int(now.timestamp() * 1000) << 80) | secrets.randbits(80)
    alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    return "".join(alphabet[(value >> shift) & 31] for shift in range(125, -1, -5))


def invitation_code(invitation_id: str, secret: str) -> str:
    # Domain separation keeps this distinct from bearer-token signatures. Deriving the
    # code lets retries return it without storing a recoverable raw token in the DB.
    digest = hmac.new(
        secret.encode(), ("telegram-invitation:" + invitation_id).encode(), hashlib.sha256
    )
    return base64.urlsafe_b64encode(digest.digest()).rstrip(b"=").decode()


def pair(session: Session, member_ref: str, secret: str, bot_username: str | None) -> PairingView:
    try:
        return _pair(session, member_ref, secret, bot_username)
    except IntegrityError:
        # A concurrent issuer won the member or outstanding-invitation natural key.
        session.rollback()
        return _pair(session, member_ref, secret, bot_username)


def _pair(session: Session, member_ref: str, secret: str, bot_username: str | None) -> PairingView:
    now = utcnow()
    if session.get(Member, member_ref) is None:
        session.add(Member(member_ref=member_ref, created_at=now, updated_at=now))
        session.flush()
    # Retire expired invitations before opening another one under the natural key.
    # A retired invitation has used_at set and no used_by_chat_id; it is never a pairing.
    session.execute(
        update(TelegramInvitation)
        .where(
            TelegramInvitation.member_ref == member_ref,
            TelegramInvitation.contact_role == "family_member",
            TelegramInvitation.used_at.is_(None),
            TelegramInvitation.expires_at <= now,
        )
        .values(used_at=now)
    )
    invitation = session.scalar(
        select(TelegramInvitation).where(
            TelegramInvitation.member_ref == member_ref,
            TelegramInvitation.contact_role == "family_member",
            TelegramInvitation.used_at.is_(None),
            TelegramInvitation.expires_at > now,
        )
    )
    if invitation is None:
        invitation_id = new_id(now)
        code = invitation_code(invitation_id, secret)
        invitation = TelegramInvitation(
            invitation_id=invitation_id,
            member_ref=member_ref,
            token_hash=_token_hash(code),
            expires_at=now + timedelta(hours=24),
        )
        session.add(invitation)
        session.commit()
    code = invitation_code(invitation.invitation_id, secret)
    return PairingView(
        code=code,
        deep_link=f"https://t.me/{bot_username}?start={code}" if bot_username else None,
        paired=False,
        configured=bool(bot_username),
        detail="Partagez ce lien avec votre proche."
        if bot_username
        else "Le lien Telegram sera disponible après configuration du bot.",
    )


def _token_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def find_open_invitation(session: Session, code: str) -> Row[tuple[str, str]] | None:
    """Read-only check that a code could still be consumed, for callers that must look at the
    member before deciding. It is not a reservation: `consume` is what arbitrates. It returns
    columns, not the entity, so that no stale invitation stays in the session's identity map."""
    return session.execute(
        select(TelegramInvitation.member_ref, TelegramInvitation.contact_role).where(
            TelegramInvitation.token_hash == _token_hash(code),
            TelegramInvitation.used_at.is_(None),
            TelegramInvitation.expires_at > utcnow(),
        )
    ).first()


def consume(
    session: Session, code: str, chat_id: int, *, commit: bool = True
) -> TelegramInvitation | None:
    """`commit=False` lets the caller make the consumption atomic with what it unlocks."""
    # One conditional write arbitrates competing webhook workers, including after restart.
    invitation = session.scalars(
        update(TelegramInvitation)
        .where(
            TelegramInvitation.token_hash == _token_hash(code),
            TelegramInvitation.used_at.is_(None),
            TelegramInvitation.expires_at > utcnow(),
        )
        .values(used_at=utcnow(), used_by_chat_id=chat_id)
        .returning(TelegramInvitation)
    ).one_or_none()
    if commit:
        session.commit()
    return invitation
