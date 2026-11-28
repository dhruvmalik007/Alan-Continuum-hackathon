"""Patient speech in, deterministic outcome out.

The patient is the only human speaker. An event is accepted only when it is
bound to the authenticated patient session, says `speaker=patient` and comes
from the patient's microphone transcript. Text the voice model generated (the
Moshi checkpoint's own text stream is a transcript of *its* speech, not the
patient's) is refused, so the agent can never trigger an alert by talking.

Every symptom is read as the patient's own. A sentence about someone else
("my husband has a fever") records nothing about the patient.

`decide` is a pure function. It performs no retrieval, calls no model and
waits for nothing, so the emergency instruction is available the moment the
transcript is.

The English patterns below cover the contract examples. For French, and for
the full red-flag list, `seed/safety/rules.py` remains the reviewed gate.
"""

from __future__ import annotations

import re

from . import POLICY_VERSION, VOICE_OUTCOME_SCHEMA
from .callbacks import parse as parse_callback
from .schema import PATIENT_SPEECH_EVENT, validate

QUALITY_FLOOR = 0.6     # below this a transcript is treated as unclear
MAX_REPEATS = 2         # unclear turns before offering a human instead

EMERGENCY_NUMBERS = {"FR": ("15", "112")}
FALLBACK_NUMBERS = ("112",)

_REL = (
    r"husband|wife|son|daughter|sister|brother|friend|neighbou?r|carer|caregiver|nurse"
    r"|grandson|granddaughter|grandchild|mother|father|partner|aide|doctor"
)
_SUBJECT = re.compile(rf"\b(?:(i)\b|(my (?:{_REL}))\b|(he|she|they)\b)")
_FEVER = re.compile(
    r"\bfever(?:ish)?\b|\b(?:have|having|had|got|running)\s+(?:a|an)\s+(?:\w+\s+)?temperature\b"
)
_BREATH = re.compile(
    r"\bcan(?:'t|not| not)? (?:barely|hardly) breathe\b"
    r"|\bcan(?:'t|not| not) (?:really )?breathe\b"
    r"|\b(?:struggling|fighting|gasping) (?:to breathe|for (?:breath|air))\b"
    r"|\bcan(?:'t|not| not) catch my breath\b"
    r"|\bshort(?:ness)? of breath\b|\bbreathless\b"
    r"|\b(?:trouble|difficulty|hard time|problems?) breathing\b|\bhard to breathe\b"
)
_BREATH_PAST = re.compile(r"\bcould(?:n't| not) (?:really )?breathe\b|\bcould (?:barely|hardly) breathe\b")
_BREATH_DENIED = re.compile(
    r"\b(?:no|not|without|never|don't have|do not have|haven't had)\b[^.;]{0,25}"
    r"\b(?:trouble|difficulty|problems?|hard time) breathing\b"
    r"|\bnot (?:very |so |really |at all )?(?:short of breath|breathless)\b|\bno shortness of breath\b"
    r"|\bbreath(?:ing)? (?:is |feels |seems )?(?:fine|ok|okay|normal|good|easy)\b"
    r"|\bcan breathe (?:fine|ok|okay|normally|well|easily)\b"
)
_CHEST = re.compile(
    r"\bchest pain\b|\bpain in (?:my|the) chest\b"
    r"|\b(?:tight|tightness|pressure|crushing)\b[^.;]{0,15}\bchest\b|\bchest (?:is|feels) (?:tight|heavy)\b"
)
# "can't" is deliberately absent: "I can't shake this fever" is not a denial.
_DENIAL = re.compile(
    r"\b(?:no|not|never|without|none)\b"
    r"|\b(?:don't|doesn't|didn't|haven't|hasn't|isn't|wasn't)\b"
)
_UNSURE = re.compile(r"\b(?:not sure|unsure|don't know|maybe|might|perhaps|i think i (?:might|may))\b")
_PAST_TIME = re.compile(
    r"\b(?:yesterday|last night|last week|last month|the other day|ago|earlier this week|this morning)\b"
)
_PAST_VERB = re.compile(r"\b(?:had|was|were|felt|got)\b")
_PRESENT = re.compile(r"\b(?:have|has|am|is|feel)\b|'(?:ve|m|s)\b")
_PERFECT = re.compile(r"(?:\b(?:have|has)|'ve)\s+(?:just\s+)?had\b")
_ONGOING = re.compile(r"\bsince\b|\bstill\b|\bagain\b")
_RESOLVED = re.compile(r"\b(?:gone|went away|has passed|has broken|is over|no longer)\b")
_HIGH = re.compile(r"\b(high|very high|bad|terrible|raging|slight|mild|low)\b")
_TEMPERATURE = re.compile(r"(\d{2,3}(?:[.,]\d)?)\s*(?:°|degrees?|deg)?\s*(celsius|fahrenheit|c|f)?\b")
_ONSET = re.compile(r"\b(yesterday|last night|this morning|last week|today|tonight)\b")
_FEELING_NOW = re.compile(r"\bi feel\b|\bi'm feeling\b|\bi am feeling\b|\bfeeling\b[^.]*\b(?:today|now)\b")
_CAREGIVER_WORDS = {"caregiver", "nurse", "aide"}
_CLAUSE = re.compile(r"\s*[,;]?\s+(?:and|but)\s+(?=(?:i|my|he|she|they|we|it)\b)|;\s*")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def emergency_numbers(country: str = "FR") -> tuple:
    return EMERGENCY_NUMBERS.get(country, FALLBACK_NUMBERS)


def emergency_instruction(country: str = "FR") -> str:
    """Fixed copy. It tells the patient what to do and claims nothing else."""
    numbers = " or ".join(emergency_numbers(country))
    return (
        "What you describe may be an emergency. I cannot examine you and I cannot call for you. "
        f"Call {numbers} now."
    )


def always_available_guidance(country: str = "FR") -> dict:
    numbers = " or ".join(emergency_numbers(country))
    return {"always_available": True, "text": f"In an emergency, call {numbers}."}


class Sessions:
    """Which session is the authenticated patient session for which person."""

    def __init__(self):
        self._sessions: dict[str, dict] = {}

    def open(self, session_id: str, participant_ref: str, role: str = "patient", authenticated: bool = True):
        self._sessions[session_id] = {
            "participant_ref": participant_ref, "role": role, "authenticated": authenticated,
        }

    def bound_to_patient(self, session_id: str, participant_ref: str) -> bool:
        session = self._sessions.get(session_id)
        return bool(
            session and session["authenticated"] and session["role"] == "patient"
            and session["participant_ref"] == participant_ref
        )


def _clean(text: str) -> str:
    text = (text or "").replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text).strip()


def _subject(clause: str, upto: int) -> str:
    last = None
    for match in _SUBJECT.finditer(clause[:upto]):
        last = match
    if last is None or last.group(1):
        return "patient"
    return "other"


def _temporality(clause: str, start: int) -> str:
    before = clause[:start]
    if _ONGOING.search(clause) or _PERFECT.search(before):
        return "current"
    if _RESOLVED.search(clause[start:]):
        return "past"
    present = _PRESENT.search(before)
    if _PAST_VERB.search(before) and not present:
        return "past"
    if _PAST_TIME.search(clause) and not present:
        return "past"
    return "current"


def _assertion(clause: str, start: int) -> str:
    before = clause[:start]
    if _UNSURE.search(before):
        return "uncertain"
    if _DENIAL.search(before):
        return "negated"
    return "affirmed"


def _reported_temperature(clause: str):
    for match in _TEMPERATURE.finditer(clause):
        value = float(match.group(1).replace(",", "."))
        unit = (match.group(2) or "")[:1].upper() or None
        if 30 <= value <= 45 or 86 <= value <= 113:
            if unit is None:
                unit = None  # the patient did not say; it stays unstated
            return {"status": "patient_reported", "value": value, "unit": unit}
    return None


def interpret(text: str) -> dict:
    """Read the patient's own words. No model, no network, no state."""
    clean = _clean(text)
    symptoms, red_flags, callback_roles = [], [], None
    temperature = None

    # Whole-utterance reading: a refusal, a report or someone else's words is
    # not a request, and a request that names nobody is asked about, not guessed.
    request = parse_callback(clean)
    if request.kind == "request":
        if "both" in request.requested:
            callback_roles = ["family_member", "caregiver"]
        else:
            wanted = {"caregiver" if t in _CAREGIVER_WORDS else "family_member" for t in request.requested}
            callback_roles = [r for r in ("family_member", "caregiver") if r in wanted]

    for sentence in _SENTENCE.split(clean):
        low_sentence = sentence.lower()

        for clause in (c for c in _CLAUSE.split(low_sentence) if c):
            fever = _FEVER.search(clause)
            if fever:
                subject = _subject(clause, fever.start())
                entry = {
                    "symptom": "fever",
                    "subject": subject,
                    "assertion": _assertion(clause, fever.start()),
                    "temporality": _temporality(clause, fever.start()),
                    "qualifiers": sorted(set(_HIGH.findall(clause[:fever.end()]))),
                    "onset": (_ONSET.search(clause) or [None])[0],
                }
                symptoms.append(entry)
                if subject == "patient" and entry["assertion"] != "negated":
                    temperature = temperature or _reported_temperature(clause)

            breath = _BREATH.search(clause)
            if breath:
                denied = bool(_BREATH_DENIED.search(clause))
                subject = _subject(clause, breath.start())
                when = _temporality(clause, breath.start())
                symptoms.append({
                    "symptom": "breathing_difficulty", "subject": subject,
                    "assertion": "negated" if denied else "affirmed",
                    "temporality": when, "qualifiers": [], "onset": (_ONSET.search(clause) or [None])[0],
                })
                if not denied and subject == "patient" and when == "current":
                    red_flags.append("breathing_difficulty")
            elif _BREATH_PAST.search(clause):
                match = _BREATH_PAST.search(clause)
                symptoms.append({
                    "symptom": "breathing_difficulty", "subject": _subject(clause, match.start()),
                    "assertion": "affirmed", "temporality": "past", "qualifiers": [],
                    "onset": (_ONSET.search(clause) or [None])[0],
                })
            elif _BREATH_DENIED.search(clause):
                symptoms.append({
                    "symptom": "breathing_difficulty", "subject": "patient", "assertion": "negated",
                    "temporality": "current", "qualifiers": [], "onset": None,
                })

            chest = _CHEST.search(clause)
            if chest:
                subject = _subject(clause, chest.start())
                assertion = _assertion(clause, chest.start())
                when = _temporality(clause, chest.start())
                symptoms.append({
                    "symptom": "chest_pain", "subject": subject, "assertion": assertion,
                    "temporality": when, "qualifiers": [], "onset": (_ONSET.search(clause) or [None])[0],
                })
                if assertion == "affirmed" and subject == "patient" and when == "current":
                    red_flags.append("chest_pain")

    # The patient's own description of how they feel now, kept word for word.
    now = [s for s in _SENTENCE.split(clean) if _FEELING_NOW.search(s.lower())]
    return {
        "symptoms": symptoms,
        "red_flags": sorted(set(red_flags)),
        "callback_roles": callback_roles,
        "callback_unspecified": request.kind == "unspecified_request",
        "temperature": temperature or {"status": "unknown"},
        "current_state_description": " ".join(now) or None,
    }


def decide(interpretation: dict, country: str = "FR", quality=None, text: str = "", unclear_count: int = 0) -> dict:
    """Turn an interpretation into what to say and do. Pure and synchronous."""
    own = [s for s in interpretation["symptoms"] if s["subject"] == "patient"]
    others = [s for s in interpretation["symptoms"] if s["subject"] != "patient"]
    actions, say, route = [], None, "continue"

    fever_now = any(
        s["symptom"] == "fever" and s["temporality"] == "current" and s["assertion"] in ("affirmed", "uncertain")
        for s in own
    )
    red_flag_earlier = any(
        s["symptom"] in ("breathing_difficulty", "chest_pain")
        and s["temporality"] == "past" and s["assertion"] == "affirmed"
        for s in own
    )
    unclear = not (text or "").strip() or (quality is not None and quality < QUALITY_FLOOR)

    record = None
    if own or interpretation["current_state_description"]:
        record = {
            "kind": "symptom_self_report",
            "reported_by": "patient",
            "symptoms": [{k: v for k, v in s.items() if k != "subject"} for s in own],
            "temperature": interpretation["temperature"] if own else {"status": "unknown"},
            "current_state_description": interpretation["current_state_description"],
        }

    if interpretation["red_flags"]:
        route = "emergency"
        say = {"copy_id": f"emergency.{country}.v1", "fixed": True, "text": emergency_instruction(country)}
        actions.append({
            "type": "telegram.notify", "kind": "urgent_notice",
            "to_roles": ["family_member", "caregiver"],
            "delivery": "immediate_parallel", "blocking": False, "recheck_authorization": True,
        })
    elif unclear and not own and not interpretation["callback_roles"] and not interpretation.get(
        "callback_unspecified"
    ):
        if unclear_count >= MAX_REPEATS:
            route = "human_handoff"
            say = {
                "copy_id": "human_handoff.v1", "fixed": True,
                "text": "I am having trouble hearing you, so I will ask a person to contact you.",
            }
            actions.append({
                "type": "telegram.notify", "kind": "contact_request",
                "to_roles": ["family_member", "caregiver"],
                "delivery": "immediate", "blocking": False, "recheck_authorization": True,
            })
        else:
            route = "repeat_request"
            say = {"copy_id": "repeat_request.v1", "fixed": True,
                   "text": "I did not catch that. Could you say it again?"}
            actions.append({"type": "ui.repeat_request"})
    else:
        if fever_now or red_flag_earlier:
            route = "assessment_offer"
            say = {
                "copy_id": "assessment_offer.v2", "fixed": True,
                "text": (
                    "I have noted what you told me. I cannot examine you. "
                    "I am letting your family member and your caregiver know now, so that one of them can "
                    "call you and arrange for a nurse or doctor to see you today."
                ),
            }
            actions.append({
                "type": "offer.human_medical_assessment",
                "protocol_ref": f"{POLICY_VERSION}#P8", "urgency": "prompt",
            })
            # Team decision, 28 Nov: a reported fever is not a "call 15" emergency,
            # but the family member and the caregiver are both told at once.
            actions.append({
                "type": "telegram.notify", "kind": "health_notice",
                "to_roles": ["family_member", "caregiver"],
                "delivery": "immediate", "blocking": False, "recheck_authorization": True,
            })
        if interpretation["callback_roles"]:
            actions.append({
                "type": "telegram.notify", "kind": "callback_request",
                "to_roles": list(interpretation["callback_roles"]),
                "delivery": "immediate", "blocking": False, "recheck_authorization": True,
            })
            if route == "continue":
                route = "callback_request"
                say = {
                    "copy_id": "callback_request.v1", "fixed": True,
                    "text": "I am sending your request now. I cannot tell you when it will be read.",
                }
        if route == "continue" and interpretation.get("callback_unspecified"):
            route = "clarify_recipient"
            say = {
                "copy_id": "clarify_recipient.v1", "fixed": True,
                "text": "Who would you like me to ask to call you: your family member or your caregiver?",
            }
        if route == "continue" and record is not None:
            route = "record_only"

    if record is not None:
        actions.append({"type": "record.symptom_self_report", "store": "restricted_patient_record"})

    return {
        "schema_version": VOICE_OUTCOME_SCHEMA,
        "accepted": True,
        "route": route,
        "say": say,
        "model_may_reply": route in ("continue", "record_only"),
        "actions": actions,
        "record": record,
        "not_about_patient": [s["symptom"] for s in others],
        "emergency_guidance": always_available_guidance(country),
        "waits_on": [],
        "uses_retrieval": False,
    }


def _reject(code: str, detail=()) -> dict:
    return {"schema_version": VOICE_OUTCOME_SCHEMA, "accepted": False, "reject_code": code, "detail": list(detail)}


def process_event(event: dict, sessions: Sessions, is_enrolled, country: str = "FR", unclear_count: int = 0) -> dict:
    """Validate one patient speech event and decide what follows from it.

    `is_enrolled(participant_ref)` says whether that person currently PASSes.
    The event text is read and dropped: it is not copied into the outcome
    except for the patient's own description of how they feel now.
    """
    if not isinstance(event, dict):
        return _reject("schema_invalid")
    if event.get("speaker") != "patient":
        return _reject("speaker_not_patient")
    if event.get("source") != "patient_microphone_stt":
        return _reject("not_patient_microphone")
    errors = validate(event, PATIENT_SPEECH_EVENT)
    if errors:
        return _reject("schema_invalid", errors)
    if not sessions.bound_to_patient(event["session_id"], event["participant_ref"]):
        return _reject("session_not_bound_to_patient")
    if not is_enrolled(event["participant_ref"]):
        return _reject("participant_not_enrolled")
    if not event["is_final"]:
        return {
            "schema_version": VOICE_OUTCOME_SCHEMA, "accepted": True, "route": "ignored_partial",
            "say": None, "model_may_reply": False, "actions": [], "record": None, "not_about_patient": [],
            "emergency_guidance": always_available_guidance(country), "waits_on": [], "uses_retrieval": False,
        }
    outcome = decide(
        interpret(event["text"]), country, event.get("transcription_quality"), event["text"], unclear_count
    )
    outcome["event_id"] = event["event_id"]
    outcome["participant_ref"] = event["participant_ref"]
    return outcome
