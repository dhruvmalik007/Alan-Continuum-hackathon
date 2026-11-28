"""Handles one Telegram update: replay guard, effects, then exactly one reply.

Order matters. The `telegram_updates` row is the replay guard and is written in the same
transaction as the effects (contact, binding, revocation): if anything fails before the commit
the row is rolled back with them, so Telegram's redelivery is processed instead of being
dropped as a duplicate. The reply is sent after the commit, so a redelivery can never send it
twice; a failed send is recorded as `send_failed` and still acknowledged, because answering
with an error would make Telegram retry the same update forever.

Nothing here logs or stores the chat id, the text of the message or the payload; only a hash
of the payload is kept.
"""

import hashlib
import json
import logging
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.telegram import TelegramUpdate
from app.services.pairing import utcnow
from app.services.telegram_sender import TelegramSender

log = logging.getLogger("continuum.telegram")

HELP_REPLY = (
    "Bonjour, je suis l'assistant Continuum. "
    "Pour vous relier à un proche, ouvrez le lien d'invitation qu'il vous a transmis. "
    "Commandes : /aide pour ce message, /frequence pour régler la fréquence des messages, "
    "/stop pour ne plus recevoir de messages."
)


@dataclass(frozen=True)
class Incoming:
    """The only fields read from an update. `text` is never stored or logged."""

    update_id: int
    chat_id: int | None = None
    chat_type: str | None = None
    text: str | None = None


def parse_update(raw: bytes) -> Incoming | None:
    """None for anything that is not a well-formed update: there is nothing to answer."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or not _is_int(data.get("update_id")):
        return None
    update_id = data["update_id"]
    message = data.get("message")
    chat = message.get("chat") if isinstance(message, dict) else None
    if not isinstance(chat, dict) or not _is_int(chat.get("id")):
        return Incoming(update_id)
    text = message.get("text")
    chat_type = chat.get("type")
    return Incoming(
        update_id,
        chat["id"],
        chat_type if isinstance(chat_type, str) else "",
        text if isinstance(text, str) else None,
    )


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def reply_for(session: Session, incoming: Incoming) -> str:
    """The fixed French reply for one message. Effects are added to `session`, not committed."""
    return HELP_REPLY


def handle_update(session: Session, sender: TelegramSender, raw: bytes) -> None:
    incoming = parse_update(raw)
    if incoming is None:
        return
    now = utcnow()
    row = TelegramUpdate(
        update_id=incoming.update_id,
        received_at=now,
        payload_hash=hashlib.sha256(raw).hexdigest(),
        status="received",
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError:
        # A replay (or a concurrent twin that won the primary key): nothing more to do.
        session.rollback()
        return
    reply = reply_for(session, incoming) if incoming.chat_id is not None else None
    row.status = "processed" if reply is not None else "ignored"
    row.processed_at = utcnow()
    session.commit()
    if reply is None or incoming.chat_id is None:
        return
    if not sender.send_message(incoming.chat_id, reply):
        row.status = "send_failed"
        session.commit()
