"""The evening routine: one check-in, then one update per recipient, exactly once.

    18:30 local   one accessible in-app check-in to the patient
    19:00 local   one private Telegram message to the family member and one to
                  the caregiver, saying which of three things happened:
                    replied    - the patient answered
                    no_reply   - the check-in was accepted but not answered
                    technical  - the app could not send the check-in

Times are the patient's own local calendar and IANA time zone. Each routine
message has one durable key, (participant_id, local_date, recipient_id,
"evening"), so a second tick, a restart or a replayed event cannot send it
twice. A failed recipient is retried without touching the other one.

Explicit requests for help and emergency notices do not wait for 19:00.

The engine never opens a network connection. It is handed a sender; the demo
hands it `DryRunTelegram`, which only records what would be sent.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from .contacts import SCOPE_CONTACT, SCOPE_EVENING, SCOPE_URGENT, can_dispatch
from .schema import CHECKIN_REPLY_EVENT, validate

CHECKIN_OPTIONS = ("I'm OK", "Please contact me")
DEFAULT_CHECKIN = "18:30"
DEFAULT_UPDATE = "19:00"
DEFAULT_TZ = "Europe/Paris"
MAX_ATTEMPTS = 3
THEY = {"subject": "they", "object": "them", "possessive": "their"}
_FINAL = ("sent", "skipped_unauthorized", "invalidated")
# The provider may or may not have accepted the message. Sending again could
# deliver it twice, so these are reported as unknown and never retried.
AMBIGUOUS_SEND_ERRORS = ("timeout", "delivery_unknown")
# Trying again cannot help: there is no real chat, the recipient blocked the bot,
# or the bot itself is misconfigured. Reported as failed and left alone.
PERMANENT_SEND_ERRORS = (
    "no_real_chat", "chat_not_private", "chat_unreachable", "recipient_blocked_bot",
    "bot_token_rejected", "rejected",
)


class SendError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def local_to_utc(day: date, hhmm: str, tz: ZoneInfo) -> datetime:
    """A wall-clock time on the patient's calendar, as an instant.

    When clocks go back the first occurrence is used. When they go forward and
    the wall time does not exist, the instant that follows the gap is used.
    """
    hour, minute = (int(part) for part in hhmm.split(":"))
    return datetime.combine(day, time(hour, minute)).replace(tzinfo=tz).astimezone(timezone.utc)


def valid_evening_times(checkin: str, update: str) -> bool:
    """The patient may choose the times, as long as the check-in comes first."""
    try:
        a, b = time.fromisoformat(checkin), time.fromisoformat(update)
    except ValueError:
        return False
    return a < b


def evening_key(participant_id: str, local_date: str, recipient_id: str) -> str:
    return f"{participant_id}|{local_date}|{recipient_id}|evening"


def render(kind: str, plan: dict, name: str | None = None) -> str:
    """Message text. A name and a status: no diagnosis, no medicine, no transcript.

    Every message starts from the patient's name, because one caregiver may follow
    several patients in the same chat. `name` overrides the short name when that
    chat needs the full one (see EveningEngine._name_for).
    """
    name = name or plan["display_name"]
    pron = plan.get("pronouns") or THEY
    obj, poss = pron["object"], pron["possessive"]
    return {
        "replied": f"{name} replied to {poss} evening check-in.",
        "no_reply": f"We haven't received {name}'s evening reply. Could you check in with {obj}?",
        "technical": (
            f"The app could not send {name}'s evening check-in today. "
            f"This is a technical message and says nothing about how {name} is."
        ),
        "replied_late": f"Update: {name} has now replied to {poss} evening check-in.",
        "callback_request": f"{name} would like you to call {obj}.",
        "contact_request": f"{name} asked to be contacted. Could you get in touch with {obj}?",
        "health_notice": f"{name} reported not feeling well during a check-in. Could you call {obj} today?",
        "urgent_notice": (
            f"{name} may need urgent help and has been told to call 15 or 112. "
            f"Please try to reach {obj} now."
        ),
    }[kind]


def build_plan(record: dict, passed: bool, ready: dict, participant_ref: str) -> dict:
    """What the engine needs for one person, read fresh from the record."""
    identity = record.get("identity") or {}
    prefs = record.get("preferences") or {}
    return {
        "participant_id": record["participant_id"],
        "participant_ref": participant_ref,
        "display_name": identity.get("preferred_name") or "The patient",
        "full_name": identity.get("full_name") or identity.get("preferred_name") or "The patient",
        "pronouns": identity.get("pronouns") or dict(THEY),
        "time_zone": identity.get("time_zone") or DEFAULT_TZ,
        "checkin_time": prefs.get("checkin_time_local") or DEFAULT_CHECKIN,
        "update_time": prefs.get("update_time_local") or DEFAULT_UPDATE,
        "enrolled": bool(passed),
        "schedule_active": ready.get("state") == "ready",
        "paused": bool(prefs.get("paused", False)),
        "recipients": [
            {
                "recipient_id": c["contact_id"],
                "role": c["role"],
                "chat_ref": (c.get("chat_binding") or {}).get("chat_ref"),
                "may": {s: can_dispatch(c, s) for s in (SCOPE_EVENING, SCOPE_CONTACT, SCOPE_URGENT)},
            }
            for c in record.get("contacts") or []
        ],
    }


def new_store() -> dict:
    return {"checkins": {}, "evening": {}, "immediate": {}, "planned": {}, "seen_events": [], "invalidated": {}}


class DryRunTelegram:
    """Records what would be sent. There is no network code in this class."""

    real_dispatch = False

    def __init__(self, fail_times: dict | None = None, fail_edit: bool = False, timeout_for=()):
        self.outbox: list[dict] = []
        self._fail = dict(fail_times or {})
        self._timeout = set(timeout_for)
        self.fail_edit = fail_edit
        self._count = 0

    def send(self, recipient: dict, text: str, key: str) -> str:
        rid = recipient["recipient_id"]
        if rid in self._timeout:
            raise SendError("timeout")
        if self._fail.get(rid, 0) > 0:
            self._fail[rid] -= 1
            raise SendError("simulated_send_failure")
        self._count += 1
        ref = f"dryrun-msg-{self._count:04d}"
        # A real sender would call sendMessage with chat_id = recipient["chat_ref"].
        # The destination is not written to the outbox.
        self.outbox.append({
            "method": "sendMessage", "dedupe_key": key, "recipient_ref": rid,
            "role": recipient["role"], "text": text, "message_ref": ref, "dry_run": True,
        })
        return ref

    def edit(self, recipient: dict, message_ref: str, text: str, key: str) -> None:
        if self.fail_edit:
            raise SendError("simulated_edit_failure")
        self.outbox.append({
            "method": "editMessageText", "dedupe_key": key, "recipient_ref": recipient["recipient_id"],
            "role": recipient["role"], "text": text, "message_ref": message_ref, "dry_run": True,
        })


class DryRunCheckin:
    """The in-app check-in sender. `fail_times` maps participant_id -> failures to simulate."""

    def __init__(self, fail_times: dict | None = None):
        self.sent: list[dict] = []
        self._fail = dict(fail_times or {})

    def __call__(self, plan: dict, local_date: str) -> bool:
        pid = plan["participant_id"]
        if self._fail.get(pid, 0) > 0:
            self._fail[pid] -= 1
            raise SendError("simulated_checkin_failure")
        self.sent.append({
            "participant_ref": plan["participant_ref"], "local_date": local_date,
            "channel": "in_app", "options": list(CHECKIN_OPTIONS), "dry_run": True,
        })
        return True


class EveningEngine:
    """Drives the routine from a clock the caller supplies.

    `plans` is a callable returning the current plan for every person. It is
    called on every tick and every dispatch, so a revoked authorization, a
    pause or a cancelled enrollment takes effect immediately.
    """

    def __init__(self, plans, checkin_sender, telegram, store: dict | None = None,
                 session_ok=None, max_attempts: int = MAX_ATTEMPTS):
        self._plans = plans
        self.checkin_sender = checkin_sender
        self.telegram = telegram
        self.store = store if store is not None else new_store()
        self.session_ok = session_ok or (lambda session_id, participant_ref: True)
        self.max_attempts = max_attempts

    # -- persistence -------------------------------------------------------

    def save(self, path) -> None:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.store, handle, indent=2, ensure_ascii=False)

    @staticmethod
    def load_store(path) -> dict:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    # -- helpers -----------------------------------------------------------

    def _active(self, plan: dict) -> bool:
        return plan["enrolled"] and plan["schedule_active"]

    def _plan(self, participant_id=None, participant_ref=None):
        for plan in self._plans():
            if plan["participant_id"] == participant_id or (
                participant_ref is not None and plan["participant_ref"] == participant_ref
            ):
                return plan
        return None

    def _name_for(self, plan: dict, recipient: dict) -> str:
        """The patient's name as this particular chat needs it.

        One caregiver can follow several patients through the same Telegram chat.
        If two of them share a first name, the short name would be ambiguous in
        that chat, so the full name is used there. Other chats keep the short one.
        """
        chat = recipient.get("chat_ref")
        if chat is None:
            return plan["display_name"]
        for other in self._plans():
            if (
                other["participant_id"] != plan["participant_id"]
                and other["enrolled"]
                and other["display_name"] == plan["display_name"]
                and any(r.get("chat_ref") == chat for r in other["recipients"])
            ):
                return plan.get("full_name") or plan["display_name"]
        return plan["display_name"]

    @staticmethod
    def _kind(checkin: dict) -> str:
        if checkin.get("reply"):
            return "replied"
        return "no_reply" if checkin["status"] == "accepted" else "technical"

    # -- planning ----------------------------------------------------------

    def plan_day(self, local_day: date) -> list[dict]:
        """What a complete, unpaused day schedules. Stored so a cancel can void it."""
        items = []
        d = local_day.isoformat()
        for plan in self._plans():
            if not self._active(plan) or plan["paused"]:
                continue
            tz = ZoneInfo(plan["time_zone"])
            pid = plan["participant_id"]
            items.append({
                "type": "checkin", "key": f"{pid}|{d}|checkin", "participant_id": pid,
                "participant_ref": plan["participant_ref"], "local_date": d,
                "local_time": plan["checkin_time"], "time_zone": plan["time_zone"],
                "due_utc": local_to_utc(local_day, plan["checkin_time"], tz).isoformat(),
                "channel": "in_app", "options": list(CHECKIN_OPTIONS), "status": "planned",
            })
            for r in plan["recipients"]:
                if not r["may"][SCOPE_EVENING]:
                    continue
                items.append({
                    "type": "evening_message", "key": evening_key(pid, d, r["recipient_id"]),
                    "participant_id": pid, "participant_ref": plan["participant_ref"],
                    "recipient_ref": r["recipient_id"], "role": r["role"], "local_date": d,
                    "local_time": plan["update_time"], "time_zone": plan["time_zone"],
                    "due_utc": local_to_utc(local_day, plan["update_time"], tz).isoformat(),
                    "channel": "telegram_private_chat", "status": "planned",
                })
        for item in items:
            self.store["planned"].setdefault(item["key"], item)
        return items

    def invalidate(self, participant_id: str, reason: str) -> int:
        """Void everything not yet delivered for a person who is no longer enrolled."""
        count = 0
        for bucket in ("planned", "checkins", "evening", "immediate"):
            for item in self.store[bucket].values():
                if item.get("participant_id") == participant_id and item["status"] in (
                    "planned", "pending", "failed"
                ):
                    item["status"] = "invalidated"
                    item["invalidated_because"] = reason
                    count += 1
        self.store["invalidated"][participant_id] = reason
        return count

    # -- the clock ---------------------------------------------------------

    def tick(self, now: datetime) -> list[dict]:
        """Do whatever is due at `now`. Safe to call any number of times."""
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        log: list[dict] = []
        for plan in self._plans():
            if not self._active(plan):
                continue
            pid = plan["participant_id"]
            self._retry_immediate(plan, now, log)
            if plan["paused"]:
                continue
            tz = ZoneInfo(plan["time_zone"])
            local_day = now.astimezone(tz).date()
            d = local_day.isoformat()
            due_checkin = local_to_utc(local_day, plan["checkin_time"], tz)
            due_update = local_to_utc(local_day, plan["update_time"], tz)
            checkin = self.store["checkins"].get(f"{pid}|{d}")
            if now >= due_checkin:
                if checkin is None:
                    checkin = {
                        "participant_id": pid, "local_date": d, "status": "failed", "attempts": 0,
                        "reply": None, "sent_at": None, "last_error": None,
                    }
                    self.store["checkins"][f"{pid}|{d}"] = checkin
                    if now >= due_update:
                        checkin["last_error"] = "window_missed"
                    else:
                        self._attempt_checkin(plan, d, now, checkin, log)
                elif checkin["status"] == "failed" and now < due_update and checkin["attempts"] < self.max_attempts:
                    self._attempt_checkin(plan, d, now, checkin, log)
            if now >= due_update and checkin is not None and checkin["status"] != "invalidated":
                for recipient in plan["recipients"]:
                    self._evening(plan, recipient, d, now, checkin, log)
        return log

    def _attempt_checkin(self, plan, d, now, checkin, log) -> None:
        checkin["attempts"] += 1
        try:
            accepted = bool(self.checkin_sender(plan, d))
            error = None if accepted else "not_accepted"
        except SendError as exc:
            accepted, error = False, exc.code
        checkin["status"] = "accepted" if accepted else "failed"
        checkin["last_error"] = error
        if accepted:
            checkin["sent_at"] = now.isoformat()
        planned = self.store["planned"].get(f"{plan['participant_id']}|{d}|checkin")
        if planned and accepted:
            planned["status"] = "done"
        log.append({
            "action": "checkin.send", "participant_ref": plan["participant_ref"], "local_date": d,
            "result": checkin["status"], "attempt": checkin["attempts"], "options": list(CHECKIN_OPTIONS),
        })

    def _evening(self, plan, recipient, d, now, checkin, log) -> None:
        pid, rid = plan["participant_id"], recipient["recipient_id"]
        key = evening_key(pid, d, rid)
        item = self.store["evening"].get(key)
        if item and (item["status"] in _FINAL or item["attempts"] >= self.max_attempts):
            return
        kind = self._kind(checkin)
        if item is None:
            item = {
                "key": key, "participant_id": pid, "local_date": d, "recipient_id": rid,
                "role": recipient["role"], "status": "pending", "kind": kind, "attempts": 0,
                "message_ref": None, "text": None, "last_error": None,
            }
            self.store["evening"][key] = item
        item["kind"] = kind
        # Authorization is rechecked here, at dispatch, not taken from onboarding.
        if not recipient["may"][SCOPE_EVENING]:
            item["status"] = "skipped_unauthorized"
            log.append({"action": "evening.skip", "dedupe_key": key, "reason": "authorization"})
            return
        text = render(kind, plan, self._name_for(plan, recipient))
        item["attempts"] += 1
        try:
            ref = self.telegram.send(recipient, text, key)
        except SendError as exc:
            item["status"], item["last_error"] = "failed", exc.code
            if exc.code in PERMANENT_SEND_ERRORS:
                item["attempts"] = self.max_attempts
        else:
            item.update(status="sent", message_ref=ref, text=text, sent_at=now.isoformat(), last_error=None)
            planned = self.store["planned"].get(key)
            if planned:
                planned["status"] = "done"
        log.append({
            "action": "evening.send", "dedupe_key": key, "role": recipient["role"], "kind": kind,
            "result": item["status"], "attempt": item["attempts"],
        })

    # -- replies -----------------------------------------------------------

    def on_reply(self, reply: dict, now: datetime) -> dict:
        """An authenticated button press or patient voice reply to the check-in."""
        errors = validate(reply, CHECKIN_REPLY_EVENT)
        if errors:
            return {"status": "rejected", "reason": "schema_invalid", "detail": errors}
        if reply["event_id"] in self.store["seen_events"]:
            return {"status": "duplicate_ignored"}
        if not self.session_ok(reply["session_id"], reply["participant_ref"]):
            return {"status": "rejected", "reason": "session_not_bound_to_patient"}
        plan = self._plan(participant_ref=reply["participant_ref"])
        if plan is None or not self._active(plan):
            return {"status": "rejected", "reason": "participant_not_enrolled"}
        self.store["seen_events"].append(reply["event_id"])

        pid = plan["participant_id"]
        tz = ZoneInfo(plan["time_zone"])
        local_day = now.astimezone(tz).date()
        d = local_day.isoformat()
        checkin = self.store["checkins"].get(f"{pid}|{d}")
        if checkin is None:
            return {"status": "no_open_checkin"}
        late = now >= local_to_utc(local_day, plan["update_time"], tz)
        result = {"status": "recorded", "late": late, "edits": [], "immediate": []}

        if checkin["reply"] is None:
            checkin["reply"] = {
                "event_id": reply["event_id"], "channel": reply["channel"],
                "choice": reply["choice"], "at": now.isoformat(), "late": late,
            }
            if late:
                # The welfare alert already went out. Update the incident and,
                # where Telegram allows it, correct the message in place.
                checkin["incident"] = {"status": "resolved_by_late_reply", "at": now.isoformat()}
                for recipient in plan["recipients"]:
                    text = render("replied_late", plan, self._name_for(plan, recipient))
                    key = evening_key(pid, d, recipient["recipient_id"])
                    item = self.store["evening"].get(key)
                    if not item or item["status"] != "sent" or item["kind"] not in ("no_reply", "technical"):
                        continue
                    if not recipient["may"][SCOPE_EVENING]:
                        continue
                    try:
                        self.telegram.edit(recipient, item["message_ref"], text, key)
                    except SendError as exc:
                        item["edit_error"] = exc.code
                        result["edits"].append({"dedupe_key": key, "edited": False})
                    else:
                        item.update(kind="replied_late", text=text, edited_at=now.isoformat())
                        item.pop("edit_error", None)
                        result["edits"].append({"dedupe_key": key, "edited": True})
        if reply["choice"] == "contact_me":
            result["immediate"] = self.notify_now(
                pid, reply["event_id"], "contact_request", ("family_member", "caregiver"), now
            )
        return result

    # -- immediate notices -------------------------------------------------

    def notify_now(self, participant_id, event_id, kind, roles, now: datetime) -> list[dict]:
        """A callback request, a contact request or an urgent notice. Never waits for 19:00."""
        plan = self._plan(participant_id=participant_id)
        if plan is None or not plan["enrolled"]:
            return []
        out = []
        for recipient in plan["recipients"]:
            if recipient["role"] not in roles:
                continue
            key = f"{participant_id}|{event_id}|{recipient['recipient_id']}|{kind}"
            item = self.store["immediate"].get(key)
            if item is None:
                item = {
                    "key": key, "participant_id": participant_id, "recipient_id": recipient["recipient_id"],
                    "role": recipient["role"], "kind": kind, "status": "pending", "attempts": 0,
                    "message_ref": None, "last_error": None,
                }
                self.store["immediate"][key] = item
                self._send_immediate(plan, recipient, item, now)
            out.append({"dedupe_key": key, "role": item["role"], "kind": kind, "result": item["status"]})
        return out

    def _send_immediate(self, plan, recipient, item, now) -> None:
        scope = SCOPE_URGENT if item["kind"] == "urgent_notice" else SCOPE_CONTACT
        if not recipient["may"][scope]:
            item["status"] = "skipped_unauthorized"
            return
        item["attempts"] += 1
        try:
            text = render(item["kind"], plan, self._name_for(plan, recipient))
            ref = self.telegram.send(recipient, text, item["key"])
        except SendError as exc:
            item["status"] = "delivery_unknown" if exc.code in AMBIGUOUS_SEND_ERRORS else "failed"
            item["last_error"] = exc.code
            if exc.code in PERMANENT_SEND_ERRORS:
                item["attempts"] = self.max_attempts
        else:
            item.update(status="sent", message_ref=ref, sent_at=now.isoformat(), last_error=None)

    def retry_immediate(self, now: datetime) -> list[dict]:
        """Retry failed immediate notices, and nothing else.

        Separate from `tick` so that a callback request never waits for, or
        starts, the 18:30 / 19:00 routine. Authorization is rechecked per send.
        """
        log: list[dict] = []
        for plan in self._plans():
            if plan["enrolled"]:
                self._retry_immediate(plan, now, log)
        return log

    def _retry_immediate(self, plan, now, log) -> None:
        by_id = {r["recipient_id"]: r for r in plan["recipients"]}
        for item in self.store["immediate"].values():
            if (
                item["participant_id"] == plan["participant_id"]
                and item["status"] == "failed"
                and item["attempts"] < self.max_attempts
                and item["recipient_id"] in by_id
            ):
                self._send_immediate(plan, by_id[item["recipient_id"]], item, now)
                log.append({"action": "immediate.retry", "dedupe_key": item["key"], "result": item["status"]})
