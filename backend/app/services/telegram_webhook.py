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
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enrollment_support import Contact
from app.models.telegram import TelegramChatBinding, TelegramUpdate
from app.services import pairing, telegram_bindings
from app.services.pairing import new_id, utcnow
from app.services.telegram_sender import TelegramSender

log = logging.getLogger("continuum.telegram")

HELP_REPLY = (
    "Bonjour, je suis l'assistant Continuum. "
    "Pour vous relier à un proche, ouvrez le lien d'invitation qu'il vous a transmis. "
    "Commandes : /aide pour ce message, /frequence pour régler la fréquence des messages, "
    "/stop pour ne plus recevoir de messages."
)
# No table holds a notification frequency yet (member_preferences has two fixed slot times),
# so the command only says so rather than pretending to save a choice.
FREQUENCY_UNAVAILABLE = (
    "Le réglage de la fréquence des messages n'est pas encore disponible. "
    "En attendant, envoyez /stop si vous ne souhaitez plus recevoir de messages."
)
STOP_OK = (
    "C'est noté : vous ne recevrez plus de messages de Continuum sur Telegram. "
    "Pour être relié à nouveau, demandez un nouveau lien d'invitation à votre proche."
)
START_OK = (
    "Merci, votre compte Telegram est relié. Vous recevrez ici les messages de Continuum. "
    "Envoyez /aide pour la liste des commandes, ou /stop pour ne plus en recevoir."
)
START_INVALID = (
    "Ce lien d'invitation n'est plus valable. "
    "Demandez à votre proche de vous en envoyer un nouveau."
)
START_ALREADY = "Cette conversation est déjà reliée. Envoyez /aide pour la liste des commandes."
START_CONFLICT = "Ce lien ne peut pas être utilisé. Contactez la personne qui vous l'a envoyé."
GROUP_REFUSED = (
    "Pour votre sécurité, ce service ne fonctionne que dans une conversation privée avec le bot. "
    "Ouvrez-la et réessayez."
)

# What an invitation code looks like (URL-safe base64): anything else is not looked up at all.
_CODE = re.compile(r"[A-Za-z0-9_-]{16,64}")
# "/start@some_bot payload": the suffix is how Telegram addresses a bot in a shared chat.
_COMMAND = re.compile(r"/(\w+)(?:@\w+)?(?:\s+(\S+))?")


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


def reply_for(session: Session, incoming: Incoming, chat_id: int) -> str | None:
    """The fixed French reply for one message, or None when it deserves none. Effects are
    added to `session`, not committed. The text received is never echoed."""
    match = _COMMAND.match(incoming.text or "")
    if incoming.chat_type != "private":
        # Only a command gets an answer in a shared chat: replying to every message would
        # turn the bot into noise there.
        return GROUP_REFUSED if match else None
    command, argument = (match.group(1).lower(), match.group(2)) if match else ("", None)
    if command == "start" and argument:
        return _start(session, chat_id, argument)
    if command == "frequence":
        return FREQUENCY_UNAVAILABLE
    if command == "stop":
        return _stop(session, chat_id)
    return HELP_REPLY


def _stop(session: Session, chat_id: int) -> str:
    """Revoke the link and the opt-in. The same reply whether or not there was a link, and
    nothing changes on a second call, so that it can be replayed safely."""
    binding = _binding_for_chat(session, chat_id)
    if binding is not None:
        if binding.revoked_at is None:
            binding.revoked_at = utcnow()
        contact = session.get(Contact, binding.contact_id)
        if contact is not None:
            contact.recipient_opt_in = False
    return STOP_OK


def _binding_for_chat(session: Session, chat_id: int) -> TelegramChatBinding | None:
    # Internal to this service: the webhook is the one place that meets a chat_id on the way in.
    return session.scalar(select(TelegramChatBinding).where(TelegramChatBinding.chat_id == chat_id))


def _start(session: Session, chat_id: int, code: str) -> str:
    if not _CODE.fullmatch(code):
        return START_INVALID
    invitation = pairing.find_open_invitation(session, code)
    if invitation is None:
        return START_INVALID
    chat_binding = _binding_for_chat(session, chat_id)
    if chat_binding is not None and chat_binding.revoked_at is None:
        return START_ALREADY
    contact = session.scalar(
        select(Contact).where(
            Contact.member_ref == invitation.member_ref, Contact.role == invitation.contact_role
        )
    )
    contact_binding = None
    if contact is not None:
        contact_binding = session.scalar(
            select(TelegramChatBinding).where(TelegramChatBinding.contact_id == contact.contact_id)
        )
    if contact_binding is not None and contact_binding.revoked_at is None:
        return START_CONFLICT
    if chat_binding is not None and chat_binding is not contact_binding:
        return START_CONFLICT
    # The conditional write is what arbitrates two workers racing for the same code.
    if pairing.consume(session, code, chat_id, commit=False) is None:
        return START_INVALID
    now = utcnow()
    if contact is None:
        contact = Contact(
            contact_id=new_id(now),
            member_ref=invitation.member_ref,
            role=invitation.contact_role,
            # Telegram's display name is not copied: nothing identifying is needed here.
            full_name="Proche",
        )
        session.add(contact)
    contact.uses_telegram = True
    contact.bot_started_at = now
    contact.recipient_opt_in = True
    contact.opted_in_at = now
    session.flush()
    if contact_binding is None:
        telegram_bindings.create_binding(session, contact.contact_id, chat_id, commit=False)
    else:
        contact_binding.chat_ref = telegram_bindings.new_chat_ref()
        contact_binding.verified = True
        contact_binding.verified_at = now
        contact_binding.revoked_at = None
        session.flush()
    return START_OK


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
    chat_id = incoming.chat_id
    reply = reply_for(session, incoming, chat_id) if chat_id is not None else None
    row.status = "processed" if reply is not None else "ignored"
    row.processed_at = utcnow()
    session.commit()
    if reply is None or chat_id is None:
        return
    if not sender.send_message(chat_id, reply):
        row.status = "send_failed"
        session.commit()
