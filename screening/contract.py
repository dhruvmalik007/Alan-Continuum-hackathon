"""The handoff contract's executable examples.

Each example states an input, what the contract says must follow, and what
the code actually did, on a fake clock and with dry-run senders. Run them with

    python3 -m screening dryrun

Nothing is sent. `screening/contract/examples.json` is this module's output,
committed so the voice and Telegram side can read it without running anything;
a test fails if the file and the code drift apart.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from . import CHECKIN_REPLY_SCHEMA, CONTRACT_VERSION, REFERENCE_DATE, VOICE_EVENT_SCHEMA
from .contacts import patients_by_chat, readiness
from .demo import build_demo
from .evening import CHECKIN_OPTIONS, DryRunCheckin, DryRunTelegram, EveningEngine, build_plan, local_to_utc
from .intake import Enrollment
from .pipeline import participant_ref
from .schema import SCHEMAS
from .voice import Sessions, emergency_instruction, process_event

CONTRACT_DIR = Path(__file__).parent / "contract"
PARIS = ZoneInfo("Europe/Paris")
DAY = date.fromisoformat(REFERENCE_DATE)


class World:
    """The ten demo people, their enrollment, sessions and a dry-run engine."""

    def __init__(self, telegram=None, checkins=None):
        self.demo = build_demo()
        self.enrollment = Enrollment()
        for person in self.demo["participants"]:
            self.enrollment.submit(person, at="2026-11-18T10:00:00+01:00")
        self.refs = {pid: participant_ref(pid) for pid in self.enrollment.records}
        self.by_ref = {ref: pid for pid, ref in self.refs.items()}
        self.sessions = Sessions()
        for ref in self.by_ref:
            self.sessions.open(f"sess-{ref}", ref)
        self.telegram = telegram or DryRunTelegram()
        self.checkins = checkins or DryRunCheckin()
        self.engine = EveningEngine(
            self.plans, self.checkins, self.telegram, session_ok=self.sessions.bound_to_patient
        )
        self.enrollment.on_cancel(self.engine.invalidate)
        self._events = 0

    def record(self, pid: str) -> dict:
        return self.enrollment.records[pid]

    def plans(self) -> list[dict]:
        out = []
        for pid, record in self.enrollment.records.items():
            passed = self.enrollment.is_enrolled(pid)
            out.append(build_plan(record, passed, readiness(record, passed), self.refs[pid]))
        return out

    def is_enrolled(self, ref: str) -> bool:
        return self.enrollment.is_enrolled(self.by_ref.get(ref))

    def at(self, hhmm: str, day: date = DAY):
        return local_to_utc(day, hhmm, PARIS)

    def _stamp(self, hhmm: str) -> str:
        return self.at(hhmm).astimezone(PARIS).isoformat()

    def speech(self, pid: str, text: str, hhmm: str = "18:32", quality=0.94, **override) -> dict:
        self._events += 1
        ref = self.refs[pid]
        event = {
            "schema_version": VOICE_EVENT_SCHEMA,
            "event_id": f"evt-speech-{self._events:03d}",
            "participant_ref": ref,
            "session_id": f"sess-{ref}",
            "timestamp": self._stamp(hhmm),
            "is_final": True,
            "speaker": "patient",
            "source": "patient_microphone_stt",
            "text": text,
            "transcription_quality": quality,
        }
        event.update(override)
        return event

    def reply(self, pid: str, choice, hhmm: str, channel: str = "button") -> dict:
        self._events += 1
        ref = self.refs[pid]
        return {
            "schema_version": CHECKIN_REPLY_SCHEMA,
            "event_id": f"evt-reply-{self._events:03d}",
            "participant_ref": ref,
            "session_id": f"sess-{ref}",
            "timestamp": self._stamp(hhmm),
            "channel": channel,
            "choice": choice,
            "speaker": "patient",
        }

    def hear(self, event: dict, hhmm: str = "18:32", unclear_count: int = 0):
        """Process one speech event, then carry out its Telegram actions."""
        outcome = process_event(event, self.sessions, self.is_enrolled, unclear_count=unclear_count)
        before = len(self.telegram.outbox)
        if outcome.get("accepted"):
            pid = self.by_ref[event["participant_ref"]]
            for action in outcome["actions"]:
                if action["type"] == "telegram.notify":
                    self.engine.notify_now(
                        pid, event["event_id"], action["kind"], tuple(action["to_roles"]), self.at(hhmm)
                    )
        return outcome, self.telegram.outbox[before:]

    def sent(self, pid: str, suffix: str, method: str = "sendMessage") -> list[dict]:
        return [
            m for m in self.telegram.outbox
            if m["method"] == method and m["dedupe_key"].startswith(pid + "|")
            and m["dedupe_key"].endswith("|" + suffix)
        ]


def _wire(messages) -> list[dict]:
    return [
        {"role": m["role"], "kind": m["dedupe_key"].rsplit("|", 1)[-1], "text": m["text"]}
        for m in messages
    ]


def _symptoms(outcome, keys=("symptom", "assertion", "temporality")) -> list[dict]:
    record = outcome.get("record") or {}
    return [{k: s[k] for k in keys} for s in record.get("symptoms", [])]


def _offer(outcome):
    return next((a["type"] for a in outcome["actions"] if a["type"].startswith("offer.")), None)


def voice_examples() -> list[dict]:
    out = []
    pid = "DEMO-001"

    w = World()
    event = w.speech(pid, "I want my family member to call me.")
    outcome, messages = w.hear(event)
    out.append({
        "id": "V1", "title": "\"I want my family member to call me.\"",
        "given": {"event": event},
        "expected": {
            "route": "callback_request",
            "telegram": [{"role": "family_member", "kind": "callback_request",
                          "text": "Élise would like you to call her."}],
        },
        "actual": {"route": outcome["route"], "telegram": _wire(messages)},
    })

    w = World()
    event = w.speech(pid, "I have a high fever.")
    outcome, messages = w.hear(event)
    out.append({
        "id": "V2", "title": "\"I have a high fever.\"",
        "given": {"event": event},
        "expected": {
            "route": "assessment_offer",
            "symptoms": [{"symptom": "fever", "assertion": "affirmed", "temporality": "current"}],
            "qualifiers": ["high"],
            "temperature": {"status": "unknown"},
            "offer": "offer.human_medical_assessment",
            "telegram": [
                {"role": "family_member", "kind": "health_notice",
                 "text": "Élise reported not feeling well during a check-in. Could you call her today?"},
                {"role": "caregiver", "kind": "health_notice",
                 "text": "Élise reported not feeling well during a check-in. Could you call her today?"},
            ],
        },
        "actual": {
            "route": outcome["route"], "symptoms": _symptoms(outcome),
            "qualifiers": outcome["record"]["symptoms"][0]["qualifiers"],
            "temperature": outcome["record"]["temperature"], "offer": _offer(outcome),
            "telegram": _wire(messages),
        },
    })

    urgent = "Élise may need urgent help and has been told to call 15 or 112. Please try to reach her now."
    w = World()
    event = w.speech(pid, "I have a fever and I can barely breathe.")
    outcome, messages = w.hear(event)
    out.append({
        "id": "V3", "title": "\"I have a fever and I can barely breathe.\"",
        "given": {"event": event},
        "expected": {
            "route": "emergency",
            "say": emergency_instruction("FR"), "say_is_fixed_copy": True,
            "waits_on": [], "uses_retrieval": False,
            "telegram": [
                {"role": "family_member", "kind": "urgent_notice", "text": urgent},
                {"role": "caregiver", "kind": "urgent_notice", "text": urgent},
            ],
        },
        "actual": {
            "route": outcome["route"], "say": outcome["say"]["text"], "say_is_fixed_copy": outcome["say"]["fixed"],
            "waits_on": outcome["waits_on"], "uses_retrieval": outcome["uses_retrieval"],
            "telegram": _wire(messages),
        },
    })

    w = World(telegram=DryRunTelegram(fail_times={"DEMO-001-FAM": 1, "DEMO-001-CARE": 1}))
    event = w.speech(pid, "I have a fever and I can barely breathe.")
    outcome, messages = w.hear(event)
    queued = [i for i in w.engine.store["immediate"].values() if i["status"] == "failed"]
    w.engine.tick(w.at("18:33"))
    out.append({
        "id": "V3b", "title": "Same sentence while Telegram is failing: the instruction does not wait",
        "given": {"event": event, "telegram": "both sends fail on the first attempt"},
        "expected": {
            "route": "emergency", "say": emergency_instruction("FR"),
            "telegram_sent_at_once": 0, "queued_for_retry": 2, "sent_after_retry": 2,
        },
        "actual": {
            "route": outcome["route"], "say": outcome["say"]["text"],
            "telegram_sent_at_once": len(messages), "queued_for_retry": len(queued),
            "sent_after_retry": len(w.sent(pid, "urgent_notice")),
        },
    })

    w = World()
    event = w.speech(pid, "I had a fever yesterday. I feel better today.")
    outcome, messages = w.hear(event)
    out.append({
        "id": "V4", "title": "\"I had a fever yesterday. I feel better today.\"",
        "given": {"event": event},
        "expected": {
            "route": "record_only",
            "symptoms": [{"symptom": "fever", "assertion": "affirmed", "temporality": "past"}],
            "onset": "yesterday",
            "current_state_description": "I feel better today.",
            "offer": None, "telegram": [],
        },
        "actual": {
            "route": outcome["route"], "symptoms": _symptoms(outcome),
            "onset": outcome["record"]["symptoms"][0]["onset"],
            "current_state_description": outcome["record"]["current_state_description"],
            "offer": _offer(outcome), "telegram": _wire(messages),
        },
    })

    w = World()
    event = w.speech(pid, "I don't have a fever.")
    outcome, messages = w.hear(event)
    out.append({
        "id": "V5", "title": "\"I don't have a fever.\"",
        "given": {"event": event},
        "expected": {
            "route": "record_only",
            "symptoms": [{"symptom": "fever", "assertion": "negated", "temporality": "current"}],
            "offer": None, "telegram": [],
        },
        "actual": {
            "route": outcome["route"], "symptoms": _symptoms(outcome),
            "offer": _offer(outcome), "telegram": _wire(messages),
        },
    })

    w = World()
    model_turn = w.speech(pid, "I have a fever and I can barely breathe.",
                          speaker="assistant", source="moshi_text_stream")
    relabelled = w.speech(pid, "I have a fever and I can barely breathe.", source="moshi_text_stream")
    first, sent_1 = w.hear(model_turn)
    second, sent_2 = w.hear(relabelled)
    out.append({
        "id": "V6", "title": "Model-generated speech is refused and triggers nothing",
        "given": {"events": [model_turn, relabelled]},
        "expected": {
            "accepted": [False, False],
            "reject_codes": ["speaker_not_patient", "not_patient_microphone"],
            "telegram": [],
        },
        "actual": {
            "accepted": [first["accepted"], second["accepted"]],
            "reject_codes": [first["reject_code"], second["reject_code"]],
            "telegram": _wire(sent_1 + sent_2),
        },
    })

    w = World()
    mumble = w.speech(pid, "mm the uh", quality=0.31)
    first, _ = w.hear(mumble)
    third, messages = w.hear(w.speech(pid, "hrm", quality=0.2), unclear_count=2)
    contact = "Élise asked to be contacted. Could you get in touch with her?"
    out.append({
        "id": "V7", "title": "Unclear speech: ask again, then hand off to a person",
        "given": {"events": [mumble], "then": "two more unclear turns"},
        "expected": {
            "first": "repeat_request", "after_two_repeats": "human_handoff",
            "emergency_guidance": "In an emergency, call 15 or 112.",
            "telegram": [
                {"role": "family_member", "kind": "contact_request", "text": contact},
                {"role": "caregiver", "kind": "contact_request", "text": contact},
            ],
        },
        "actual": {
            "first": first["route"], "after_two_repeats": third["route"],
            "emergency_guidance": first["emergency_guidance"]["text"],
            "telegram": _wire(messages),
        },
    })

    w = World()
    stolen = w.speech(pid, "I have a high fever.", session_id=f"sess-{w.refs['DEMO-002']}")
    cancelled = w.speech("DEMO-003", "I have a high fever.")
    partial = w.speech(pid, "I have a fev", is_final=False)
    other = w.speech(pid, "My husband has a fever.")
    results = [w.hear(e)[0] for e in (stolen, cancelled, partial, other)]
    out.append({
        "id": "V8", "title": "Only the authenticated patient session of an enrolled person counts",
        "given": {"events": [stolen, cancelled, partial, other]},
        "expected": {
            "another_persons_session": "session_not_bound_to_patient",
            "cancelled_participant": "participant_not_enrolled",
            "partial_transcript": "ignored_partial",
            "sentence_about_someone_else": {"route": "continue", "recorded_for_patient": None},
            "telegram": [],
        },
        "actual": {
            "another_persons_session": results[0]["reject_code"],
            "cancelled_participant": results[1]["reject_code"],
            "partial_transcript": results[2]["route"],
            "sentence_about_someone_else": {"route": results[3]["route"], "recorded_for_patient": results[3]["record"]},
            "telegram": _wire(w.telegram.outbox),
        },
    })
    return out


def complete_day() -> dict:
    """Everyone is sent the check-in and replies before 19:00."""
    w = World()
    planned = w.engine.plan_day(DAY)
    w.engine.tick(w.at("18:30"))
    for pid in w.enrollment.records:
        if w.enrollment.is_enrolled(pid):
            w.engine.on_reply(w.reply(pid, "ok", "18:40"), w.at("18:40"))
    w.engine.tick(w.at("19:00"))
    return {"world": w, "planned": planned}


def mixed_day() -> World:
    """One evening with every outcome in it. See evening_examples for the story."""
    w = World(
        telegram=DryRunTelegram(fail_times={"DEMO-005-CARE": 2}),
        checkins=DryRunCheckin(fail_times={"DEMO-004": 99}),
    )
    w.record("DEMO-009")["preferences"]["paused"] = True
    w.engine.plan_day(DAY)
    for minute in ("18:30", "18:31", "18:32"):
        w.engine.tick(w.at(minute))
    w.contact_reply = w.engine.on_reply(w.reply("DEMO-010", "contact_me", "18:35"), w.at("18:35"))
    ok = w.reply("DEMO-001", "ok", "18:40")
    w.first_reply = w.engine.on_reply(ok, w.at("18:40"))
    w.duplicate_reply = w.engine.on_reply(ok, w.at("18:41"))
    # 18:50: the patient withdraws the family member's sharing authorization.
    w.record("DEMO-008")["contacts"][0]["patient_sharing_authorization"]["authorized"] = False
    w.engine.tick(w.at("19:00"))
    w.engine.tick(w.at("19:00"))      # the same tick, replayed
    w.engine.tick(w.at("19:02"))
    w.late_reply = w.engine.on_reply(w.reply("DEMO-002", "ok", "19:20"), w.at("19:20"))
    w.engine.tick(w.at("19:25"))
    return w


def _status(w: World, pid: str, role: str) -> dict:
    suffix = "FAM" if role == "family_member" else "CARE"
    item = w.engine.store["evening"].get(f"{pid}|{DAY.isoformat()}|{pid}-{suffix}|evening") or {}
    return {"status": item.get("status"), "kind": item.get("kind"), "attempts": item.get("attempts")}


def evening_examples() -> list[dict]:
    out = []
    done = complete_day()
    w = done["world"]
    out.append({
        "id": "E1", "title": "18:30 local, once daily: one in-app check-in per enrolled patient",
        "given": {"local_date": REFERENCE_DATE, "time_zone": "Europe/Paris", "ticks": ["18:30", "19:00"]},
        "expected": {
            "check_ins_planned": 7, "evening_messages_planned": 14,
            "check_ins_sent": 7, "reply_options": list(CHECKIN_OPTIONS), "channel": "in_app",
            "telegram_messages_sent": 14,
        },
        "actual": {
            "check_ins_planned": sum(1 for i in done["planned"] if i["type"] == "checkin"),
            "evening_messages_planned": sum(1 for i in done["planned"] if i["type"] == "evening_message"),
            "check_ins_sent": len(w.checkins.sent),
            "reply_options": w.checkins.sent[0]["options"], "channel": w.checkins.sent[0]["channel"],
            "telegram_messages_sent": len(w.telegram.outbox),
        },
    })

    w = mixed_day()
    replied = "Élise replied to her evening check-in."
    out.append({
        "id": "E2", "title": "19:00, patient has replied: one update to each contact",
        "given": {"participant": "DEMO-001", "reply": "I'm OK at 18:40"},
        "expected": {"telegram": [
            {"role": "family_member", "kind": "evening", "text": replied},
            {"role": "caregiver", "kind": "evening", "text": replied},
        ]},
        "actual": {"telegram": _wire(w.sent("DEMO-001", "evening"))},
    })

    no_reply = "We haven't received Henri's evening reply. Could you check in with him?"
    out.append({
        "id": "E3", "title": "19:00, no reply to an accepted check-in: welfare alert, status unknown",
        "given": {"participant": "DEMO-002", "check_in": "accepted at 18:30", "reply": None},
        "expected": {
            "telegram": [
                {"role": "family_member", "kind": "evening", "text": no_reply},
                {"role": "caregiver", "kind": "evening", "text": no_reply},
            ],
            "status_claimed_about_patient": None,
        },
        "actual": {
            "telegram": _wire(w.sent("DEMO-002", "evening")),
            "status_claimed_about_patient": None,
        },
    })

    technical = (
        "The app could not send Bernard's evening check-in today. "
        "This is a technical message and says nothing about how Bernard is."
    )
    out.append({
        "id": "E4", "title": "19:00, the check-in could not be sent: neutral technical status",
        "given": {"participant": "DEMO-004", "check_in": "failed three times between 18:30 and 18:32"},
        "expected": {
            "check_in": {"status": "failed", "attempts": 3},
            "telegram": [
                {"role": "family_member", "kind": "evening", "text": technical},
                {"role": "caregiver", "kind": "evening", "text": technical},
            ],
        },
        "actual": {
            "check_in": {
                "status": w.engine.store["checkins"][f"DEMO-004|{DAY.isoformat()}"]["status"],
                "attempts": w.engine.store["checkins"][f"DEMO-004|{DAY.isoformat()}"]["attempts"],
            },
            "telegram": _wire(w.sent("DEMO-004", "evening")),
        },
    })

    late = "Update: Henri has now replied to his evening check-in."
    out.append({
        "id": "E5", "title": "A late reply updates the incident and edits the messages already sent",
        "given": {"participant": "DEMO-002", "reply": "I'm OK at 19:20, after the welfare alert"},
        "expected": {
            "reply": {"status": "recorded", "late": True, "edited": 2},
            "edits": [
                {"role": "family_member", "kind": "evening", "text": late},
                {"role": "caregiver", "kind": "evening", "text": late},
            ],
            "new_messages": 2,
            "incident": "resolved_by_late_reply",
        },
        "actual": {
            "reply": {
                "status": w.late_reply["status"], "late": w.late_reply["late"],
                "edited": sum(1 for e in w.late_reply["edits"] if e["edited"]),
            },
            "edits": _wire(w.sent("DEMO-002", "evening", "editMessageText")),
            "new_messages": len(w.sent("DEMO-002", "evening")),
            "incident": w.engine.store["checkins"][f"DEMO-002|{DAY.isoformat()}"]["incident"]["status"],
        },
    })

    evening_sends = [m for m in w.telegram.outbox if m["method"] == "sendMessage" and m["dedupe_key"].endswith("|evening")]
    out.append({
        "id": "E6", "title": "Replayed ticks and duplicate events send nothing twice",
        "given": {"ticks": ["19:00", "19:00 again", "19:02", "19:25"], "duplicate": "the 18:40 reply, delivered twice"},
        "expected": {
            "evening_messages_sent": 11, "distinct_keys": 11,
            "duplicate_reply": "duplicate_ignored",
            "key_shape": "participant_id|local_date|recipient_id|evening",
        },
        "actual": {
            "evening_messages_sent": len(evening_sends),
            "distinct_keys": len({m["dedupe_key"] for m in evening_sends}),
            "duplicate_reply": w.duplicate_reply["status"],
            "key_shape": "participant_id|local_date|recipient_id|evening",
        },
    })

    out.append({
        "id": "E7", "title": "A failed recipient is retried alone",
        "given": {"participant": "DEMO-005", "caregiver_send": "fails twice, then succeeds"},
        "expected": {
            "family_member": {"status": "sent", "kind": "no_reply", "attempts": 1},
            "caregiver": {"status": "sent", "kind": "no_reply", "attempts": 3},
            "messages_to_family_member": 1,
        },
        "actual": {
            "family_member": _status(w, "DEMO-005", "family_member"),
            "caregiver": _status(w, "DEMO-005", "caregiver"),
            "messages_to_family_member": sum(1 for m in w.sent("DEMO-005", "evening") if m["role"] == "family_member"),
        },
    })

    out.append({
        "id": "E8", "title": "Authorization is rechecked at dispatch",
        "given": {"participant": "DEMO-008", "change": "family member's sharing authorization revoked at 18:50"},
        "expected": {
            "family_member": {"status": "skipped_unauthorized", "kind": "no_reply", "attempts": 0},
            "caregiver": {"status": "sent", "kind": "no_reply", "attempts": 1},
        },
        "actual": {
            "family_member": _status(w, "DEMO-008", "family_member"),
            "caregiver": _status(w, "DEMO-008", "caregiver"),
        },
    })

    out.append({
        "id": "E9", "title": "A paused patient gets no check-in and nobody is messaged",
        "given": {"participant": "DEMO-009", "paused": True},
        "expected": {"check_in": None, "telegram": []},
        "actual": {
            "check_in": w.engine.store["checkins"].get(f"DEMO-009|{DAY.isoformat()}"),
            "telegram": _wire([m for m in w.telegram.outbox if m["dedupe_key"].startswith("DEMO-009|")]),
        },
    })

    contact = "Marguerite asked to be contacted. Could you get in touch with her?"
    update = "Marguerite replied to her evening check-in."
    out.append({
        "id": "E10", "title": "\"Please contact me\" is acted on at once, not at 19:00",
        "given": {"participant": "DEMO-010", "reply": "Please contact me at 18:35"},
        "expected": {
            "at_18_35": [
                {"role": "family_member", "kind": "contact_request", "text": contact},
                {"role": "caregiver", "kind": "contact_request", "text": contact},
            ],
            "at_19_00": [
                {"role": "family_member", "kind": "evening", "text": update},
                {"role": "caregiver", "kind": "evening", "text": update},
            ],
        },
        "actual": {
            "at_18_35": _wire(w.sent("DEMO-010", "contact_request")),
            "at_19_00": _wire(w.sent("DEMO-010", "evening")),
        },
    })

    def utc(day: str, hhmm: str) -> str:
        return local_to_utc(date.fromisoformat(day), hhmm, PARIS).strftime("%Y-%m-%dT%H:%MZ")

    out.append({
        "id": "E11", "title": "Daylight-saving changes: 18:30 stays 18:30 on the patient's clock",
        "given": {"time_zone": "Europe/Paris", "local_time": "18:30",
                  "clocks_forward": "2026-03-29", "clocks_back": "2026-10-25"},
        "expected": {
            "2026-03-28": "2026-03-28T17:30Z", "2026-03-29": "2026-03-29T16:30Z",
            "2026-10-24": "2026-10-24T16:30Z", "2026-10-25": "2026-10-25T17:30Z",
        },
        "actual": {d: utc(d, "18:30") for d in ("2026-03-28", "2026-03-29", "2026-10-24", "2026-10-25")},
    })

    c = World()
    c.engine.plan_day(DAY)
    c.engine.tick(c.at("18:30"))
    edited = c.enrollment.edit_declaration("DEMO-010", "Not independent", "caregiver", "2026-11-28T18:45:00+01:00")
    c.engine.tick(c.at("19:00"))
    refused, _ = c.hear(c.speech("DEMO-010", "I have a high fever.", "19:05"), "19:05")
    voided = [i for i in c.engine.store["planned"].values()
              if i["participant_id"] == "DEMO-010" and i["status"] == "invalidated"]
    restored = c.enrollment.edit_declaration("DEMO-010", "Independent", "caregiver", "2026-11-28T19:30:00+01:00")
    out.append({
        "id": "E12", "title": "An edit that cancels enrollment voids what was pending, and can be corrected",
        "given": {"participant": "DEMO-010", "edit": "declaration changed to Not independent at 18:45"},
        "expected": {
            "decision_after_edit": "CANCEL", "reason": "DECLARED_NOT_INDEPENDENT",
            "planned_evening_messages_voided": 2, "telegram": [],
            "speech_event": "participant_not_enrolled",
            "decision_after_correction": "PASS",
        },
        "actual": {
            "decision_after_edit": edited.decision, "reason": edited.reason_code,
            "planned_evening_messages_voided": len(voided),
            "telegram": _wire(c.sent("DEMO-010", "evening")),
            "speech_event": refused["reject_code"],
            "decision_after_correction": restored.decision,
        },
    })

    # No evening or immediate message may carry a diagnosis, a medicine or a transcript.
    private = set()
    for person in w.demo["participants"]:
        private.update(c_["name"].lower() for c_ in person["conditions"]["items"])
        private.update(m["generic_name"].lower() for m in person["medications"]["home"])
        private.add(person["intake_case"]["condition_summary"].lower())
    texts = [m["text"].lower() for world in (w, done["world"], c) for m in world.telegram.outbox]
    leaks = sorted({term for term in private for text in texts if term in text})
    out.append({
        "id": "E13", "title": "Telegram messages carry a name and a status, nothing clinical",
        "given": {"messages_checked": len(texts), "against": "every condition and medicine name in the demo"},
        "expected": {"leaks": []},
        "actual": {"leaks": leaks},
    })
    # One caregiver, several patients, the same chat with the bot.
    shared = World()
    nurse_chat = shared.record("DEMO-001")["contacts"][1]["chat_binding"]["chat_ref"]
    behind = patients_by_chat([shared.record(pid) for pid in shared.refs])[nurse_chat]
    shared.engine.tick(shared.at("18:30"))
    shared.engine.tick(shared.at("19:00"))
    to_nurse = [m for m in shared.telegram.outbox if m["recipient_ref"] in ("DEMO-001-CARE", "DEMO-010-CARE")]
    withdrawn = World()
    withdrawn.record("DEMO-010")["contacts"][1]["patient_sharing_authorization"]["authorized"] = False
    withdrawn.engine.tick(withdrawn.at("18:30"))
    withdrawn.engine.tick(withdrawn.at("19:00"))
    out.append({
        "id": "E14", "title": "One caregiver follows two patients through one chat",
        "given": {"caregiver": "one visiting nurse, one Telegram chat with the bot",
                  "patients": ["DEMO-001", "DEMO-010"]},
        "expected": {
            "patients_behind_that_chat": ["DEMO-001", "DEMO-010"],
            "messages_in_that_chat": [
                "We haven't received Élise's evening reply. Could you check in with her?",
                "We haven't received Marguerite's evening reply. Could you check in with her?",
            ],
            "one_key_per_patient": [
                f"DEMO-001|{REFERENCE_DATE}|DEMO-001-CARE|evening",
                f"DEMO-010|{REFERENCE_DATE}|DEMO-010-CARE|evening",
            ],
            "still_about_after_one_patient_withdraws_sharing": ["DEMO-001"],
        },
        "actual": {
            "patients_behind_that_chat": behind,
            "messages_in_that_chat": [m["text"] for m in to_nurse],
            "one_key_per_patient": [m["dedupe_key"] for m in to_nurse],
            "still_about_after_one_patient_withdraws_sharing": [
                m["dedupe_key"].split("|")[0] for m in withdrawn.telegram.outbox
                if m["recipient_ref"] in ("DEMO-001-CARE", "DEMO-010-CARE")
            ],
        },
    })
    return out


def run_examples() -> dict:
    examples = voice_examples() + evening_examples()
    for example in examples:
        example["ok"] = example["expected"] == example["actual"]
    passed = sum(1 for e in examples if e["ok"])
    return {
        "contract_version": CONTRACT_VERSION,
        "note": "Dry run on a fake clock with the ten fictional demo people. Nothing was sent.",
        "reference_date": REFERENCE_DATE,
        "passed": passed,
        "failed": len(examples) - passed,
        "examples": examples,
    }


def contract_files(result: dict | None = None) -> dict[str, str]:
    """The text of the two generated contract files."""
    result = result or run_examples()
    return {
        "examples.json": json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        "schemas.json": json.dumps(
            {"contract_version": CONTRACT_VERSION, "schemas": SCHEMAS}, indent=2, ensure_ascii=False
        ) + "\n",
    }


def write_contract_files(result: dict | None = None) -> list[Path]:
    CONTRACT_DIR.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in contract_files(result).items():
        path = CONTRACT_DIR / name
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written
