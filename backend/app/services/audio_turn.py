"""Audio turn: one recording of the patient to the approved reply, as text and as audio.

Three steps, in this order: the speech worker turns the recording into words, the voice
turn (safety rules, her file, retrieval, dispatcher) decides the reply and any message, and
the speech worker reads that reply aloud. The worker never decides anything, and a failure
to speak never loses the reply.
"""

import base64
import hashlib
from typing import Literal, Protocol

from app.services.speech import SpeechUnavailableError
from app.services.voice_turn import VoiceTurnService
from app.views.ai import ChatRequestView

# The longest message the voice turn accepts (ChatRequestView.message).
MAX_HEARD_CHARS = 1000


class Speech(Protocol):
    def transcribe(self, audio: bytes, language: str | None = None) -> str: ...

    def synthesize(self, text: str) -> bytes: ...


class AudioTurnService:
    def __init__(self, turn: VoiceTurnService, speech: Speech) -> None:
        self._turn = turn
        self._speech = speech

    def authenticate(self, authorization: str | None) -> tuple[str, str]:
        return self._turn.authenticate(authorization)

    def handle(
        self,
        identity: tuple[str, str],
        audio: bytes,
        utterance_id: str | None,
        language: Literal["en", "fr"] | None,
    ) -> dict[str, object]:
        heard = self._speech.transcribe(audio, language)[:MAX_HEARD_CHARS]
        # Built here, not parsed from a client: the words come from the patient's own
        # microphone through our worker, and "nothing heard" is a valid thing to pass on.
        request = ChatRequestView.model_construct(
            message=heard,
            # The recording names the utterance: a resent recording is a retry, while the
            # same words said again later ("yes", "my daughter") are a new utterance.
            utterance_id=utterance_id or "aud-" + hashlib.sha256(audio).hexdigest()[:32],
            language=language,
            speaker="patient",
            source="patient_microphone_stt",
        )
        turn = self._turn.handle(identity, request)
        try:
            spoken = self._speech.synthesize(str(turn["reply"]))
        except SpeechUnavailableError:
            # The reply and any message already stand. The app speaks the text itself.
            return {"heard": heard, "turn": turn, "audio": None}
        return {
            "heard": heard,
            "turn": turn,
            "audio": {"media_type": "audio/wav", "base64": base64.b64encode(spoken).decode()},
        }
