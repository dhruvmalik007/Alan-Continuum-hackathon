"""Telegram contacts: onboarding, readiness and what may be shown.

Readiness is tracked separately from enrollment. A person can PASS screening
and still have no evening schedule, because a recipient has not started the
bot or the patient withdrew a sharing authorization.

The phone number is contact metadata. Messages go to the chat ID that a
recipient bound by starting the bot in their own private chat; a bot cannot
write to someone who has not started it.
"""

from __future__ import annotations

import hashlib
import re

ROLES = ("family_member", "caregiver")
E164 = re.compile(r"\+[1-9]\d{6,14}")
# French mobile numbers reserved for fiction: 06 39 98 00 00 to 06 39 98 99 99.
FICTION_RANGE_FR = re.compile(r"\+3363998\d{4}")

SCOPE_EVENING = "evening_status"
SCOPE_CONTACT = "contact_request"
SCOPE_URGENT = "urgent_notice"


class OnboardingError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def format_phone(e164: str) -> str:
    """+33639980101 -> +33 6 39 98 01 01"""
    if FICTION_RANGE_FR.fullmatch(e164 or "") or re.fullmatch(r"\+33\d{9}", e164 or ""):
        d = e164[3:]
        return f"+33 {d[0]} {d[1:3]} {d[3:5]} {d[5:7]} {d[7:9]}"
    return e164 or ""


def mask_phone(e164: str) -> str:
    """For the shareable export: keep the country and prefix, hide the rest."""
    shown = format_phone(e164)
    if shown.startswith("+33 "):
        return shown[:-5] + "** **"
    return (e164 or "")[:4] + "*" * max(0, len(e164 or "") - 4)


def contact_issues(record: dict, require_fiction_range: bool = False) -> list[str]:
    """Structural problems with a record's two contacts."""
    out = []
    contacts = record.get("contacts") or []
    for role in ROLES:
        n = sum(1 for c in contacts if c.get("role") == role)
        if n != 1:
            out.append(f"expected exactly one {role}, found {n}")
    if len(contacts) != 2:
        out.append(f"expected two contacts, found {len(contacts)}")
    phones = [c.get("phone_e164") for c in contacts]
    patient_phone = (record.get("identity") or {}).get("patient_phone")
    for phone in phones + [patient_phone]:
        if not phone or not E164.fullmatch(phone):
            out.append(f"{phone!r} is not an E.164 number")
        elif require_fiction_range and not FICTION_RANGE_FR.fullmatch(phone):
            out.append(f"{phone} is outside the French fiction range")
    if len(set(phones + [patient_phone])) != len(phones) + 1:
        out.append("telephone numbers are not distinct")
    return out


def binding_blockers(contact: dict) -> list[str]:
    """Why this contact has no usable private chat. Empty means onboarding is complete."""
    out = []
    if not contact.get("uses_telegram"):
        out.append("does not use Telegram")
    if not (contact.get("recipient_opt_in") or {}).get("opted_in"):
        out.append("recipient has not opted in")
    if not contact.get("bot_started_at"):
        out.append("recipient has not started the bot")
    binding = contact.get("chat_binding") or {}
    if not binding.get("verified") or not binding.get("chat_ref"):
        out.append("no verified chat binding")
    elif binding.get("chat_type") != "private":
        out.append("chat binding is not a private chat")
    return out


def contact_blockers(contact: dict, scope: str | None = None) -> list[str]:
    """Why a message may not go to this contact right now. Empty means it may."""
    out = []
    auth = contact.get("patient_sharing_authorization") or {}
    if not auth.get("authorized"):
        out.append("patient sharing authorization missing or revoked")
    elif scope and scope not in (auth.get("scope") or []):
        out.append(f"patient did not authorize {scope}")
    return out + binding_blockers(contact)


def can_dispatch(contact: dict, scope: str) -> bool:
    """Rechecked at every dispatch, not cached from onboarding."""
    return not contact_blockers(contact, scope)


def readiness(record: dict, passed: bool) -> dict:
    """The contact-readiness state shown in the register."""
    if not passed:
        return {"state": "not_applicable_cancelled", "evening_schedule_active": False, "blockers": []}
    blockers = list(contact_issues(record))
    prefs = record.get("preferences") or {}
    if not ((record.get("consent") or {}).get("notification_permission") or {}).get("granted"):
        blockers.append("patient notification permission not granted")
    # The schedule needs two verified private chats. Each contact's sharing
    # authorization is a separate question, asked again at every dispatch.
    for contact in record.get("contacts") or []:
        for reason in binding_blockers(contact):
            blockers.append(f"{contact.get('role')}: {reason}")
    ready = not blockers
    return {
        "state": "ready" if ready else "blocked",
        "evening_schedule_active": ready and not prefs.get("paused", False),
        "paused": bool(prefs.get("paused", False)),
        "recipients_authorized_now": sum(
            1 for c in record.get("contacts") or [] if can_dispatch(c, SCOPE_EVENING)
        ),
        "verified_private_chat_bindings": sum(
            1 for c in record.get("contacts") or []
            if (c.get("chat_binding") or {}).get("verified")
            and (c.get("chat_binding") or {}).get("chat_type") == "private"
        ),
        "blockers": blockers,
    }


def patients_by_chat(records) -> dict:
    """Chat reference -> the participants whose messages go to that chat.

    Usually one. A caregiver who follows several patients has one chat with the
    bot, so that chat lists them all. Authorization, opt-in and every message
    stay per patient: the chat is only where they arrive.
    """
    out: dict = {}
    for record in records:
        for contact in record.get("contacts") or []:
            chat = (contact.get("chat_binding") or {}).get("chat_ref")
            if chat is not None and record["participant_id"] not in out.setdefault(chat, []):
                out[chat].append(record["participant_id"])
    return out


def telegram_setup_text(contact: dict) -> str:
    """One line for the PDF. Never includes the chat reference or a token."""
    parts = [
        "uses Telegram" if contact.get("uses_telegram") else "no Telegram",
        "patient authorized sharing"
        if (contact.get("patient_sharing_authorization") or {}).get("authorized")
        else "sharing NOT authorized",
        "opted in" if (contact.get("recipient_opt_in") or {}).get("opted_in") else "NOT opted in",
    ]
    started = contact.get("bot_started_at")
    parts.append(f"bot started {started[:10]}" if started else "bot NOT started")
    binding = contact.get("chat_binding") or {}
    parts.append(
        "private chat bound" if binding.get("verified") and binding.get("chat_type") == "private"
        else "no private chat bound"
    )
    return ", ".join(parts)


class Onboarding:
    """Pair a recipient's private bot chat with a single-use invitation.

    The invitation is issued for one participant and one role. The recipient
    opens the bot from it (a /start deep link) and the incoming chat ID is
    bound to that role. Only a hash of the token is kept.
    """

    def __init__(self, token_factory=None):
        self._invitations: dict[str, dict] = {}
        self._bound: dict[tuple, object] = {}
        self._factory = token_factory or self._default_token
        self._counter = 0

    def _default_token(self, participant_id: str, role: str) -> str:
        import secrets

        return secrets.token_urlsafe(24)

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def create_invitation(self, participant_id: str, role: str) -> str:
        if role not in ROLES:
            raise OnboardingError("unknown_role")
        token = self._factory(participant_id, role)
        self._invitations[self._digest(token)] = {
            "participant_id": participant_id, "role": role, "used_at": None,
        }
        return token

    def restore(self, bindings) -> None:
        """Load pairings made in an earlier run, so the same rules hold across runs."""
        for binding in bindings:
            self._bound[(binding["participant_id"], binding["role"])] = binding["chat_id"]

    def patients_of(self, chat_id) -> list[tuple]:
        """Every (participant, role) this chat is paired for, in pairing order."""
        return [key for key, bound in self._bound.items() if bound == chat_id]

    def handle_start(self, token: str, chat: dict, at: str) -> dict:
        """Called when the bot receives /start <token>. Returns the binding."""
        invitation = self._invitations.get(self._digest(token or ""))
        if invitation is None:
            raise OnboardingError("unknown_invitation")
        if invitation["used_at"] is not None:
            raise OnboardingError("invitation_already_used")
        if chat.get("type") != "private":
            raise OnboardingError("chat_not_private")
        pid, role = invitation["participant_id"], invitation["role"]
        other = next((r for r in ROLES if r != role), None)
        if self._bound.get((pid, other)) == chat.get("id"):
            raise OnboardingError("chat_already_bound_to_other_role")
        invitation["used_at"] = at
        self._bound[(pid, role)] = chat.get("id")
        return {
            "participant_id": pid,
            "role": role,
            "chat_binding": {
                "chat_type": "private",
                "chat_ref": chat.get("id"),
                "verified": True,
                "verified_at": at,
                "invitation_ref": f"invite:{pid}:{role}",
            },
            "bot_started_at": at,
            "recipient_opt_in": {"opted_in": True, "at": at},
        }
