"""The account-creation declaration, the screening rule, and enrollment state.

Three inputs decide enrollment and nothing else does:

    recorded age 70-100 inclusive  AND  participation consent current
    AND  the account creator declared the patient independent   ->  PASS

Everything else is CANCEL, immediately, with a reason. Illness, medicines,
wearable data and any model output are descriptive metadata: `evaluate` does
not receive them, so they cannot move the result.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from . import POLICY_VERSION, REFERENCE_DATE

QUESTION = "Can the patient complete their own daily check-in, using their usual accessibility aids?"
CHOICES = ("Independent", "Not independent")
PRESELECTED = None  # the form opens with neither button chosen
INDEPENDENT_MEANS = (
    "Independent means the patient can look after their own care independently, "
    "including completing their own daily check-in with their usual accessibility aids."
)

# Only text typed into the declaration field at account creation or edit can
# carry the tag. A diagnosis, a clinical note, a relative's description, a
# conversation or a model output never can, whatever words they contain.
DECLARATION_SOURCE = "account_creation_declaration"
CREATOR_ROLES = ("patient", "caregiver")

AGE_MIN, AGE_MAX = 70, 100
CONSENT_CURRENT = "current"

_SEPARATORS = re.compile(r"[,;:·|/()\[\]{}]+|\s[-–—]\s")
_NEGATION = re.compile(
    r"\bnot[ _]+(?:(?!sure\b)\w+ ){0,2}?independent\b"
    r"|\bno longer independent\b|\bnever independent\b"
    r"|\b(?:isn'?t|aren'?t|wasn'?t)\s+(?:\w+ ){0,2}?independent\b"
    r"|\bnon[- ]?independent\b"
    r"|\bun-?independent\b"
    r"|(?<![\w-])dependent(?![\w-])"
)
_HEDGE = (
    r"(?:maybe|perhaps|probably|possibly|likely|mostly|partly|partially|semi|almost|nearly"
    r"|somewhat|fairly|sometimes|usually|often|roughly|kind of|sort of|more or less"
    r"|i think|i guess|unsure if|not sure if|not sure whether|if)"
)
_UNCERTAIN = re.compile(
    r"\?"
    rf"|\b{_HEDGE}[ -]+independent\b"
    r"|\bindependent[ -]*(?:ish\b|maybe\b|perhaps\b|probably\b|i think\b|i guess\b|sometimes\b"
    r"|mostly\b|with help\b|with assistance\b|with support\b|if\b|when\b|unless\b|but\b)"
    r"|\b(?:unsure|not sure|uncertain|unknown|don'?t know|do not know|tbd|tbc|to be confirmed|n/a)\b"
)
# A trailing "independent" after one of these is a sentence about the patient,
# not a tag: "her son says she is independent".
_SENTENCE_BEFORE = {
    "is", "was", "are", "were", "be", "been", "being", "seems", "seemed", "looks",
    "very", "quite", "really", "fully", "totally", "completely", "still", "remains",
    "stays", "feels", "says", "said", "she's", "he's", "they're", "i'm", "am", "as",
    "fiercely", "so", "too", "more", "less", "once", "formerly", "previously",
}
# A leading "independent" before one of these is part of a phrase.
_PHRASE_AFTER = {"living", "of", "from"}


@dataclass(frozen=True)
class Declaration:
    """What a piece of typed text says about independence."""

    status: str | None  # "independent" | "not_independent" | None
    outcome: str        # affirmative, negated, contradictory, uncertain, blank,
                        # no_deliberate_tag, source_cannot_set_declaration
    condition_text: str = ""


def _normalise(text: str | None) -> str:
    out = unicodedata.normalize("NFKC", text or "")
    for src, dst in (("‐", "-"), ("‑", "-"), ("’", "'"), ("‘", "'")):
        out = out.replace(src, dst)
    return re.sub(r"\s+", " ", out).strip().casefold()


def _tokens(text: str) -> list[str]:
    parts = (tok.strip(".!\"'") for tok in _SEPARATORS.sub(" ", text).split())
    return [tok for tok in parts if tok]


def parse_declaration(text: str | None, source: str = DECLARATION_SOURCE) -> Declaration:
    """Read the independence tag from typed intake shorthand.

    `cancer independent` and `independent cancer` carry the affirmative tag.
    Negation takes precedence over it. Contradictory, uncertain and blank
    entries carry no tag. Text from any source other than the account
    creator's declaration field carries no tag at all.
    """
    if source != DECLARATION_SOURCE:
        return Declaration(None, "source_cannot_set_declaration")
    norm = _normalise(text)
    if not norm:
        return Declaration(None, "blank")

    negated = bool(_NEGATION.search(norm))
    rest = _NEGATION.sub(" ", norm)
    toks = _tokens(rest)
    leading = bool(toks) and toks[0] == "independent" and not (
        len(toks) > 1 and toks[1] in _PHRASE_AFTER
    )
    trailing = bool(toks) and toks[-1] == "independent" and not (
        len(toks) > 1 and toks[-2] in _SENTENCE_BEFORE
    )
    affirmative = leading or trailing

    condition = list(toks)
    if leading and condition:
        condition = condition[1:]
    if trailing and condition and condition[-1] == "independent":
        condition = condition[:-1]
    condition_text = " ".join(condition)

    if negated and affirmative:
        return Declaration(None, "contradictory", condition_text)
    if negated:
        return Declaration("not_independent", "negated", condition_text)
    if _UNCERTAIN.search(norm):
        return Declaration(None, "uncertain", condition_text)
    if affirmative:
        return Declaration("independent", "affirmative", condition_text)
    return Declaration(None, "no_deliberate_tag", condition_text)


def case_label(condition_summary: str, status: str | None) -> str:
    """The case label with the creator's tag appended, e.g. `cancer independent`."""
    tag = {"independent": " independent", "not_independent": " not independent"}.get(status, "")
    return f"{condition_summary}{tag}"


def declaration_fields(choice, entered_by_role, submitted_at, evidence_ref) -> dict:
    """The fields saved when the creator answers (or leaves blank) the question.

    `choice` is one of CHOICES, typed shorthand, or None for an unanswered form.
    """
    status = None if choice is None else parse_declaration(str(choice)).status
    return {
        "question": QUESTION,
        "independence_status": status,
        "entered_by_role": entered_by_role,
        "submitted_at": submitted_at,
        "evidence_ref": evidence_ref,
    }


# --- the rule ---------------------------------------------------------------


@dataclass(frozen=True)
class EligibilityInput:
    """Exactly the fields the rule may read."""

    age: int | None = None
    age_band: tuple | None = None            # (low, high), both inclusive
    consent_status: str | None = None
    independence_status: str | None = None
    entered_by_role: str | None = None


@dataclass(frozen=True)
class Decision:
    decision: str                # "PASS" | "CANCEL"
    reason_code: str
    reason: str
    failed: tuple = ()
    evidence_refs: tuple = ()
    policy_version: str = POLICY_VERSION

    @property
    def passed(self) -> bool:
        return self.decision == "PASS"

    def as_dict(self) -> dict:
        return {
            "decision": self.decision,
            "reason_code": self.reason_code,
            "reason": self.reason,
            "failed_criteria": list(self.failed),
            "evidence_refs": list(self.evidence_refs),
            "policy_version": self.policy_version,
        }


def parse_age_band(text) -> tuple | None:
    """`60-69` -> (60, 69). An open or unreadable band has no usable bounds."""
    match = re.fullmatch(r"\s*(\d{1,3})\s*[-–]\s*(\d{1,3})\s*", str(text or ""))
    if not match:
        return None
    low, high = int(match.group(1)), int(match.group(2))
    return (low, high) if low <= high else None


def _age_problem(inp: EligibilityInput):
    if inp.age is not None:
        if isinstance(inp.age, bool) or not isinstance(inp.age, int):
            return "AGE_UNKNOWN", "age is missing or unresolved"
        if AGE_MIN <= inp.age <= AGE_MAX:
            return None
        return "AGE_OUT_OF_RANGE", f"recorded age {inp.age} is outside {AGE_MIN}-{AGE_MAX}"
    if inp.age_band is not None:
        low, high = inp.age_band
        if low is not None and high is not None and low >= AGE_MIN and high <= AGE_MAX:
            return None
        return (
            "AGE_BAND_NOT_WITHIN_RANGE",
            f"age band {low}-{high} does not lie wholly within {AGE_MIN}-{AGE_MAX}",
        )
    return "AGE_UNKNOWN", "age is missing or unresolved"


def _consent_problem(inp: EligibilityInput):
    if inp.consent_status == CONSENT_CURRENT:
        return None
    return "CONSENT_NOT_CURRENT", f"participation consent is {inp.consent_status or 'missing'}"


def _declaration_problem(inp: EligibilityInput):
    if inp.independence_status == "not_independent":
        return "DECLARED_NOT_INDEPENDENT", "the account creator declared the patient not independent"
    if inp.independence_status != "independent":
        return "DECLARATION_MISSING", "no affirmative independence declaration is recorded"
    if inp.entered_by_role not in CREATOR_ROLES:
        return "DECLARATION_NOT_BY_CREATOR", "the declaration was not entered by the patient or a caregiver"
    return None


def evaluate(inp: EligibilityInput, evidence_refs=()) -> Decision:
    """PASS exactly when age, consent and declaration all hold. Pure function."""
    problems = [p for p in (_age_problem(inp), _consent_problem(inp), _declaration_problem(inp)) if p]
    refs = tuple(evidence_refs)
    if not problems:
        age = inp.age if inp.age is not None else f"band {inp.age_band[0]}-{inp.age_band[1]}"
        return Decision(
            "PASS",
            "ELIGIBLE",
            f"age {age} within {AGE_MIN}-{AGE_MAX}, participation consent current, "
            f"declared independent by the {inp.entered_by_role}",
            (),
            refs,
        )
    codes = tuple(code for code, _ in problems)
    return Decision("CANCEL", codes[0], "; ".join(text for _, text in problems), codes, refs)


def age_on(birth_date: str, on: str) -> int:
    born, ref = date.fromisoformat(birth_date), date.fromisoformat(on)
    return ref.year - born.year - ((ref.month, ref.day) < (born.month, born.day))


def eligibility_input(record: dict) -> tuple[EligibilityInput, tuple]:
    """Build the rule's input from a patient record, with the fields it came from.

    Reads identity (age), consent and the intake declaration. It does not open
    conditions, medications, notes or wearable data.
    """
    pid = record.get("participant_id", "?")
    identity = record.get("identity") or {}
    ref_date = identity.get("reference_date") or REFERENCE_DATE
    age, band = identity.get("age"), None
    birth = identity.get("birth_date")
    if birth:
        try:
            computed = age_on(birth, ref_date)
        except ValueError:
            computed = None
        if computed is None or (age is not None and age != computed):
            age = None  # unresolved: the two records disagree or cannot be read
        else:
            age = computed
    elif age is None and identity.get("age_band"):
        band = parse_age_band(identity["age_band"]) or (None, None)

    consent = ((record.get("consent") or {}).get("participation") or {}).get("status")
    intake = record.get("intake_case") or {}
    refs = (
        f"record:{pid}#identity.{'birth_date' if birth else 'age_band' if band else 'age'}",
        f"record:{pid}#consent.participation",
        intake.get("evidence_ref") or f"record:{pid}#intake_case.independence_status",
        f"policy:{POLICY_VERSION}#P1",
    )
    return (
        EligibilityInput(
            age=age,
            age_band=band,
            consent_status=consent,
            independence_status=intake.get("independence_status"),
            entered_by_role=intake.get("entered_by_role"),
        ),
        refs,
    )


def evaluate_record(record: dict) -> Decision:
    inp, refs = eligibility_input(record)
    return evaluate(inp, refs)


# --- enrollment state --------------------------------------------------------


class Enrollment:
    """Holds each intake and its decision, and re-evaluates on every edit.

    A CANCEL keeps the intake so the patient or caregiver can correct the
    declaration, and invalidates anything that was pending for that person.
    """

    def __init__(self):
        self.records: dict[str, dict] = {}
        self.decisions: dict[str, Decision] = {}
        self.history: list[dict] = []
        self.pending: dict[str, list[dict]] = {}
        self._on_cancel = []

    def on_cancel(self, callback) -> None:
        """Register `callback(participant_id, reason_code)` for PASS -> CANCEL."""
        self._on_cancel.append(callback)

    def submit(self, record: dict, at: str | None = None, trigger: str = "submission") -> Decision:
        pid = record["participant_id"]
        previous = self.decisions.get(pid)
        decision = evaluate_record(record)
        self.records[pid] = record
        self.decisions[pid] = decision
        self.history.append({
            "at": at,
            "participant_id": pid,
            "trigger": trigger,
            "decision": decision.decision,
            "reason_code": decision.reason_code,
            "previous": previous.decision if previous else None,
        })
        if not decision.passed:
            self._invalidate(pid, decision.reason_code)
            if previous is not None and previous.passed:
                for callback in self._on_cancel:
                    callback(pid, decision.reason_code)
        return decision

    def edit_declaration(self, pid, choice, entered_by_role, at, evidence_ref=None) -> Decision:
        record = copy.deepcopy(self.records[pid])
        fields = declaration_fields(
            choice, entered_by_role, at,
            evidence_ref or f"intake-form:{pid}:edit@{at}#independence",
        )
        intake = record.setdefault("intake_case", {})
        intake.update(fields)
        intake["case_label"] = case_label(intake.get("condition_summary", ""), fields["independence_status"])
        return self.submit(record, at, "declaration_edit")

    def set_consent(self, pid, status, at) -> Decision:
        record = copy.deepcopy(self.records[pid])
        record.setdefault("consent", {}).setdefault("participation", {}).update(
            {"status": status, "changed_at": at}
        )
        return self.submit(record, at, "consent_change")

    def is_enrolled(self, pid) -> bool:
        decision = self.decisions.get(pid)
        return bool(decision and decision.passed)

    def schedule(self, pid, action: dict) -> bool:
        """Queue an action for an enrolled person. Refused for anyone else."""
        if not self.is_enrolled(pid):
            return False
        self.pending.setdefault(pid, []).append({**action, "status": "pending"})
        return True

    def pending_for(self, pid, status: str = "pending") -> list[dict]:
        return [a for a in self.pending.get(pid, []) if a["status"] == status]

    def _invalidate(self, pid, reason_code) -> None:
        for action in self.pending.get(pid, []):
            if action["status"] == "pending":
                action["status"] = "invalidated"
                action["invalidated_because"] = reason_code
