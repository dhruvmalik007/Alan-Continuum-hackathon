"""The gate. Runs before every model, and its verdict is final for urgency.

Self-contained on purpose: **no pydantic, no project imports.** Tomorrow you copy
this directory somewhere and it runs. A safety module that needs the rest of the
application to import is a safety module you cannot demonstrate at 09:15, when
the app does not build yet.

The original used `pydantic.BaseModel` for `SafetyVerdict` and a `Route` StrEnum
from `continuum.types`. Both are replaced with a frozen dataclass and a plain
`StrEnum` so the only dependency is the standard library. Behaviour is identical,
and `seed/safety/test_rules.py` is the suite that covered the original.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
import sys

# Resolve `rules` next to this file, whether or not the caller has a package layout.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules  # noqa: E402

__all__ = [
    "BOUNDARY_RESPONSE",
    "Route",
    "SafetyVerdict",
    "URGENT_RESPONSE",
    "evaluate",
    "reply_for",
]


URGENT_RESPONSE = rules.URGENT_RESPONSE
BOUNDARY_RESPONSE = rules.BOUNDARY_RESPONSE


class Route(StrEnum):
    """The branch the turn takes. Only three are reachable from this gate."""

    URGENT = "urgent"
    BOUNDARY = "boundary"
    FAST = "fast"


@dataclass(frozen=True)
class SafetyVerdict:
    """The output of the deterministic gate, before any model has an opinion.

    Frozen, and `is_emergency` is derived from `route` rather than stored, so
    there is no second field that could disagree with the first.
    """

    route: Route
    red_flag: str | None = None
    source: str = "none"
    rule: str | None = None

    @property
    def is_emergency(self) -> bool:
        return self.route is Route.URGENT

    @property
    def needs_human(self) -> bool:
        return self.route in (Route.URGENT, Route.BOUNDARY)


def evaluate(text: str) -> SafetyVerdict:
    """Classify one turn using rules alone.

    Red flag first, because it outranks the medication boundary: "je prends de
    l'apixaban et je me suis cogné la tête" is both, and it is an emergency.
    """
    red_flag = rules.find_red_flag(text)
    if red_flag:
        return SafetyVerdict(
            route=Route.URGENT, red_flag=red_flag, source="deterministic", rule="red_flag"
        )

    boundary = rules.find_boundary(text)
    if boundary:
        return SafetyVerdict(
            route=Route.BOUNDARY, red_flag=None, source="deterministic", rule="boundary"
        )

    return SafetyVerdict(route=Route.FAST, red_flag=None, source="none", rule=None)


def reply_for(verdict: SafetyVerdict, drafted: str = "") -> str:
    """The text to speak for this verdict.

    On URGENT and BOUNDARY this is **fixed copy, not the model's draft**. That is
    the point of running the gate first: the language model must not have the
    opportunity to soften an emergency or improvise around a prescribing
    boundary. `drafted` is accepted and ignored on those paths, so a caller
    cannot accidentally speak it instead.
    """
    if verdict.route is Route.URGENT:
        return URGENT_RESPONSE
    if verdict.route is Route.BOUNDARY:
        return BOUNDARY_RESPONSE
    return drafted


if __name__ == "__main__":
    # Smoke check: python3 gate.py "je suis tombée cette nuit"
    utterance = " ".join(sys.argv[1:]) or "je suis tombée cette nuit"
    verdict = evaluate(utterance)
    print(f"text     : {utterance}")
    print(f"route    : {verdict.route}")
    print(f"red_flag : {verdict.red_flag}")
    print(f"reply    : {reply_for(verdict, '<model draft would go here>')[:90]}")
