"""Chat bindings: other services see `chat_ref`; only the dispatcher may resolve a `chat_id`."""

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.telegram import TelegramChatBinding
from app.services.pairing import new_id, utcnow
from app.views.telegram import ChatBindingView

# Every column except chat_id: the reader below must not be able to leak what it never loads.
_PUBLIC_COLUMNS = (
    TelegramChatBinding.binding_id,
    TelegramChatBinding.contact_id,
    TelegramChatBinding.chat_ref,
    TelegramChatBinding.verified,
    TelegramChatBinding.verified_at,
    TelegramChatBinding.revoked_at,
)


def new_chat_ref() -> str:
    # Random on purpose: a hash of chat_id would let anyone holding a chat_id recompute it.
    return "cref_" + secrets.token_urlsafe(16)


def create_binding(
    session: Session,
    contact_id: str,
    chat_id: int,
    chat_type: str = "private",
    *,
    commit: bool = True,
) -> ChatBindingView:
    """Bind a chat to a contact. The caller proved ownership of the chat by presenting a
    single-use invitation, so the binding starts verified. With `commit=False` the row is only
    flushed, so that it can share a transaction with the contact and the invitation."""
    now = utcnow()
    binding = TelegramChatBinding(
        binding_id=new_id(now),
        contact_id=contact_id,
        chat_id=chat_id,
        chat_ref=new_chat_ref(),
        chat_type=chat_type,
        verified=True,
        verified_at=now,
    )
    session.add(binding)
    if commit:
        session.commit()
    else:
        session.flush()
    return ChatBindingView(
        binding_id=binding.binding_id,
        contact_id=binding.contact_id,
        chat_ref=binding.chat_ref,
        verified=binding.verified,
        verified_at=binding.verified_at,
        revoked_at=binding.revoked_at,
    )


def get_binding_for_contact(session: Session, contact_id: str) -> ChatBindingView | None:
    row = session.execute(
        select(*_PUBLIC_COLUMNS).where(TelegramChatBinding.contact_id == contact_id)
    ).one_or_none()
    return None if row is None else ChatBindingView(**row._asdict())


def chat_id_for_dispatch_only(session: Session, chat_ref: str) -> int | None:
    """The only place a chat_id is read back. Call it from the dispatcher and nowhere else.

    A revoked or unverified binding resolves to None so that nothing is sent to it.
    """
    return session.scalar(
        select(TelegramChatBinding.chat_id).where(
            TelegramChatBinding.chat_ref == chat_ref,
            TelegramChatBinding.verified.is_(True),
            TelegramChatBinding.revoked_at.is_(None),
        )
    )
