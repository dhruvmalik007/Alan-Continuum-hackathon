"""Voice turn: one patient utterance to an approved reply and, sometimes, a callback request.

The turn logic itself is the repository's `screening` package (rules, records, retrieval and
the dispatcher). This service is the boundary: it authenticates the session, never takes the
patient from the request body, and returns only what the client may see.

Everything here is a dry run on fictional demo patients. No message is sent.
"""

import hashlib
import hmac
import importlib.util
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app.core.errors import ServiceUnavailableError, UnauthorizedError
from app.services import tokens
from app.views.ai import ChatRequestView

_REPO_ROOT = Path(__file__).resolve().parents[3]
_REPEAT_WINDOW = timedelta(minutes=10)
PUBLIC_FIELDS = (
    "reply",
    "model",
    "accepted",
    "utterance_id",
    "language",
    "route",
    "reply_source",
    "conversation",
    "actions",
    "duplicate",
    "speech",
)


def _screening() -> tuple[ModuleType, ModuleType, ModuleType]:
    """Import the turn engine. It sits beside `backend/` in the repository, not in `app/`."""
    if importlib.util.find_spec("screening") is None:
        if not (_REPO_ROOT / "screening" / "__init__.py").is_file():
            raise ServiceUnavailableError("Voice turn engine is not installed")
        sys.path.insert(0, str(_REPO_ROOT))
    from screening import contract, pipeline, turn

    return contract, pipeline, turn


def participant_ref(participant_id: str) -> str:
    """The `mem_` pseudonym the rest of the system uses for a participant."""
    return _screening()[1].participant_ref(participant_id)


def demo_token(secret: str, ref: str) -> str:
    """A demo session token: an HMAC of the pseudonym. Stands in for real sign-in."""
    return "demo." + hmac.new(secret.encode(), ref.encode(), hashlib.sha256).hexdigest()[:40]


def _hosted(settings: Settings) -> bool:
    return bool(
        settings.voice_model_mode == "hosted"
        and settings.hackathon_ai_base_url
        and settings.hackathon_ai_key
    )


def ai_status(settings: Settings) -> dict[str, object]:
    try:
        _screening()
        engine = True
    except ServiceUnavailableError:
        engine = False
    return {
        "configured": bool(settings.hackathon_ai_base_url and settings.hackathon_ai_key),
        "model": settings.hackathon_ai_model,
        "turn_engine": engine,
        "model_mode": "hosted" if _hosted(settings) else "offline",
        "dispatch": "dry_run",
    }


class VoiceTurnService:
    """Holds the demo records, the session tokens and the turn engine for this process."""

    def __init__(self, settings: Settings) -> None:
        if settings.voice_demo_secret is None:
            raise ServiceUnavailableError("Voice turn is not configured")
        contract, _, turn = _screening()
        # World() uses the dry-run sender: messages are recorded, never sent.
        self.world = contract.World()
        model = turn.OfflineTurnModel()
        if _hosted(settings) and settings.hackathon_ai_key is not None:
            model = turn.HostedTurnModel(
                settings.hackathon_ai_model,
                base_url=settings.hackathon_ai_base_url,
                api_key=settings.hackathon_ai_key.get_secret_value(),
            )
        self.engine = turn.TurnEngine(self.world, model=model)
        secret = settings.voice_demo_secret.get_secret_value()
        # Only enrolled participants get a session.
        self._tokens = {
            demo_token(secret, ref): ref
            for pid, ref in self.world.refs.items()
            if self.world.enrollment.is_enrolled(pid)
        }
        # Demo stand-in for real sign-in: the app's members have no screening file, so a
        # signed-in member speaks as one fictional participant. Only with dev auth on:
        # without it the signing secret is empty and nothing may be verified against it.
        self._app_identity: tuple[str, str] | None = None
        self._app_secret = ""
        if settings.voice_demo_patient is not None:
            ref = self.world.refs.get(settings.voice_demo_patient)
            if ref is None or not self.world.is_enrolled(ref):
                raise ServiceUnavailableError("Voice turn is not configured")
            if settings.dev_auth_enabled:
                self._app_identity = (ref, f"sess-{ref}")
                self._app_secret = settings.dev_auth_secret.get_secret_value()
        self._lock = threading.Lock()
        self._recent: dict[str, tuple[str, str, datetime]] = {}
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def authenticate(self, authorization: str | None) -> tuple[str, str]:
        """Bearer token to (participant pseudonym, session). Anything else is a 401."""
        scheme, _, token = (authorization or "").partition(" ")
        token = token.strip()
        if scheme.lower() == "bearer" and token:
            for known, ref in self._tokens.items():
                if hmac.compare_digest(known, token):
                    return ref, f"sess-{ref}"
            if self._app_identity and tokens.subject(token, self._app_secret) is not None:
                return self._app_identity
        raise UnauthorizedError("A patient session token is required")

    def _utterance_id(self, session: str, message: str, now: datetime) -> str:
        """A stable ID for a caller that sent none: the same words soon after are a retry."""
        digest = hashlib.sha256(message.encode()).hexdigest()
        last = self._recent.get(session)
        if last and last[0] == digest and now - last[2] < _REPEAT_WINDOW:
            return last[1]
        uid = (
            "utt-"
            + hashlib.sha256(f"{session}|{digest}|{now.isoformat()}".encode()).hexdigest()[:16]
        )
        self._recent[session] = (digest, uid, now)
        return uid

    def handle(self, identity: tuple[str, str], body: ChatRequestView) -> dict[str, object]:
        ref, session = identity
        now = self.clock()
        with self._lock:
            record = self.world.record(self.world.by_ref[ref])
            zone = ZoneInfo(record["identity"].get("time_zone") or "Europe/Paris")
            spoken_at = body.timestamp if body.timestamp and body.timestamp.tzinfo else now
            result = self.engine.handle(
                ref,
                session,
                {
                    "utterance_id": body.utterance_id
                    or self._utterance_id(session, body.message, now),
                    "text": body.message,
                    "timestamp": spoken_at.astimezone(zone).isoformat(timespec="seconds"),
                    "language": body.language or record["identity"].get("language") or "en",
                    "is_final": body.is_final,
                    "transcription_quality": body.transcription_quality,
                    "speaker": body.speaker,
                    "source": body.source,
                },
                now,
            )
        # Evidence references and the audit trail stay in self.engine.audit.
        return {key: result[key] for key in PUBLIC_FIELDS}
