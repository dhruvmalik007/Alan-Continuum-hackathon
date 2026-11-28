"""The real Telegram sender and the pairing step.

Off by default. Nothing in the application builds a `TelegramBotSender` unless
someone asks for real dispatch explicitly; the default sender only records.

What the Bot API allows shapes all of this:

* A bot cannot write to a phone number or a handle. It can only answer a chat
  whose owner has started it. So a contact is paired when *they* open their
  invitation link, which sends `/start <code>` from their own private chat.
* One person has one chat with the bot. A caregiver who follows several
  patients is paired once per patient, from the same chat, and every message
  that arrives there names its patient.
* A demo contact has an inert `demo-chat://` reference. The sender refuses
  anything that is not a real private chat ID, so demo data cannot be messaged
  by accident.

The bot token is used to build the request URL and nowhere else. It is never
logged, returned or put in an error.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from .contacts import Onboarding, OnboardingError
from .evening import SendError

API = "https://api.telegram.org"
# Telegram asks for no more than about one message per second in one chat. A
# caregiver with several patients gets several messages in the same chat.
MIN_GAP_SECONDS = 1.1
_BY_STATUS = {401: "bot_token_rejected", 403: "recipient_blocked_bot", 404: "bot_token_rejected",
              409: "webhook_active", 429: "rate_limited"}


def deep_link(bot_username: str, code: str) -> str:
    """The invitation link. Opening it sends `/start <code>` from that person's chat."""
    return f"https://t.me/{bot_username}?start={code}"


def _chat_id(recipient: dict) -> int:
    """The private chat to write to, or a SendError. Only a positive integer is one."""
    chat = recipient.get("chat_ref")
    if isinstance(chat, bool) or chat is None:
        raise SendError("no_real_chat")
    try:
        number = int(chat)
    except (TypeError, ValueError):
        raise SendError("no_real_chat") from None
    if number <= 0:
        raise SendError("chat_not_private")      # groups and channels have negative IDs
    return number


class TelegramBotSender:
    """Sends through the Telegram Bot API. These are real messages to real phones."""

    real_dispatch = True

    def __init__(self, token: str, transport=None, clock=time.monotonic, sleep=time.sleep, timeout: float = 10.0):
        if not token:
            raise ValueError("a bot token is required")
        self._token = token
        self._transport = transport or self._http
        self._clock, self._sleep, self._timeout = clock, sleep, timeout
        self._last_sent: dict[int, float] = {}
        self.last_send_error: str | None = None     # a stable code for a health check; never the token

    def __repr__(self) -> str:
        return "TelegramBotSender(token=hidden)"

    # -- transport -----------------------------------------------------------

    def _http(self, method: str, payload: dict, timeout: float | None = None):
        request = urllib.request.Request(
            f"{API}/bot{self._token}/{method}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self._timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            try:
                return json.loads(exc.read())
            except ValueError:
                return {"ok": False, "error_code": exc.code, "description": ""}
        except TimeoutError:
            # We cannot know whether Telegram took the message. Not retried.
            raise SendError("timeout") from None
        except urllib.error.URLError as exc:
            # `from None`: the original error text can contain the URL, and the URL holds the token.
            code = "timeout" if isinstance(exc.reason, TimeoutError) else "network_error"
            raise SendError(code) from None

    def call(self, method: str, payload: dict, timeout: float | None = None):
        """One Bot API call. Returns its `result`, or raises SendError with a stable code."""
        if self._transport == self._http:
            reply = self._http(method, payload, timeout)
        else:
            reply = self._transport(method, payload)
        if isinstance(reply, dict) and reply.get("ok"):
            return reply.get("result")
        if not isinstance(reply, dict):
            raise SendError("provider_error")
        status = reply.get("error_code") or 0
        description = str(reply.get("description") or "").lower()
        if status == 400:
            raise SendError("chat_unreachable" if "chat not found" in description else "rejected")
        raise SendError(_BY_STATUS.get(status, "provider_error"))

    # -- the sender interface the engine uses ----------------------------------

    def _pace(self, chat: int) -> None:
        last = self._last_sent.get(chat)
        if last is not None and self._clock() - last < MIN_GAP_SECONDS:
            self._sleep(MIN_GAP_SECONDS - (self._clock() - last))
        self._last_sent[chat] = self._clock()

    def send(self, recipient: dict, text: str, key: str) -> str:
        """Send one plain-text message to the recipient's bound private chat."""
        try:
            chat = _chat_id(recipient)
            self._pace(chat)
            message = self.call("sendMessage", {"chat_id": chat, "text": text})
        except SendError as exc:
            self.last_send_error = exc.code
            raise
        self.last_send_error = None
        return f"{chat}:{message['message_id']}"

    def edit(self, recipient: dict, message_ref: str, text: str, key: str) -> None:
        """Correct a message already sent (a late reply to the evening check-in)."""
        try:
            chat = _chat_id(recipient)
            sent_to, _, message_id = str(message_ref).partition(":")
            if not message_id.isdigit() or sent_to != str(chat):
                raise SendError("rejected")
            self.call("editMessageText", {"chat_id": chat, "message_id": int(message_id), "text": text})
        except SendError as exc:
            self.last_send_error = exc.code
            raise
        self.last_send_error = None


# --- pairing -------------------------------------------------------------------

_REPLIES = {
    "invitation_already_used": "This invitation was already used. Please ask for a new one.",
    "unknown_invitation": "I don't recognise this invitation. Please open the link you were given.",
    "chat_already_bound_to_other_role": (
        "This chat is already connected as the other contact for this patient. "
        "The family member and the caregiver each need their own chat."
    ),
    "chat_not_private": "Please write to me in a private chat.",
}


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def handle_update(update: dict, onboarding: Onboarding, at: str, names: dict) -> dict:
    """What to do with one incoming Telegram update. Pure: the caller sends the reply.

    Every branch that has a chat returns a reply. A bot that reads `/start`
    and says nothing looks dead from the phone.
    """
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    if chat.get("id") is None:
        return {"action": "ignore"}
    chat_id = chat["id"]

    def reply(text: str) -> dict:
        return {"action": "reply", "chat_id": chat_id, "reply": text}

    if chat.get("type") != "private":
        return reply(_REPLIES["chat_not_private"])
    text = str(message.get("text") or "").strip()
    if not text.startswith("/start"):
        return reply("I only send updates here. To connect, open the invitation link you were given.")
    code = text[len("/start"):].strip()
    if not code:
        return reply("To connect, open the invitation link you were given.")
    try:
        bound = onboarding.handle_start(code, {"id": chat_id, "type": "private"}, at)
    except OnboardingError as exc:
        return reply(_REPLIES.get(exc.code, "I could not connect this chat. Please ask for a new invitation."))
    # One chat can follow several patients: say who this chat now hears about.
    patients = list(dict.fromkeys(pid for pid, _ in onboarding.patients_of(chat_id)))
    who = _listed([names.get(pid, "your patient") for pid in patients])
    return {
        "action": "bound",
        "chat_id": chat_id,
        "binding": {"participant_id": bound["participant_id"], "role": bound["role"],
                    "chat_id": chat_id, "bound_at": at},
        "reply": f"Connected. You will receive updates about {who} here.",
    }


def wait_for_pairing(sender: TelegramBotSender, onboarding: Onboarding, names: dict, now,
                     rounds: int = 8, poll_seconds: int = 25) -> dict | None:
    """Long-poll until someone opens an invitation link. Returns the binding, or None.

    Uses getUpdates, which Telegram refuses (409) while a webhook is set on the
    bot: that raises SendError("webhook_active") rather than looking like silence.
    """
    offset = None
    for _ in range(rounds):
        payload = {"timeout": poll_seconds, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        for update in sender.call("getUpdates", payload, timeout=poll_seconds + 10) or []:
            offset = update["update_id"] + 1
            outcome = handle_update(update, onboarding, now(), names)
            if outcome.get("reply"):
                try:
                    sender.call("sendMessage", {"chat_id": outcome["chat_id"], "text": outcome["reply"]})
                except SendError as exc:
                    sender.last_send_error = exc.code
            if outcome["action"] == "bound":
                sender.call("getUpdates", {"offset": offset, "timeout": 0})   # mark it as read
                return outcome["binding"]
    return None


# --- real bindings over the demo's inert ones -------------------------------------


def apply_bindings(demo: dict, bindings: list[dict]) -> int:
    """Put paired chats over the demo contacts' inert references. Returns how many."""
    people = {p["participant_id"]: p for p in demo.get("participants") or []}
    applied = 0
    for binding in bindings:
        person = people.get(binding.get("participant_id"))
        contact = next((c for c in (person or {}).get("contacts", []) if c["role"] == binding.get("role")), None)
        if contact is None:
            continue
        contact["chat_binding"].update(
            chat_type="private", chat_ref=binding["chat_id"], verified=True,
            verified_at=binding.get("bound_at"), simulated=False,
        )
        contact["bot_started_at"] = binding.get("bound_at")
        contact["recipient_opt_in"] = {"opted_in": True, "at": binding.get("bound_at")}
        applied += 1
    return applied


def load_bindings(path) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("bindings", [])


def save_binding(path, binding: dict) -> None:
    """Keep one binding per (participant, role). The file is readable by its owner only."""
    path = Path(path)
    kept = [b for b in load_bindings(path)
            if (b["participant_id"], b["role"]) != (binding["participant_id"], binding["role"])]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "notice": "RESTRICTED. Real Telegram chat IDs. Git-ignored; do not share.",
        "bindings": kept + [binding],
    }, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)
