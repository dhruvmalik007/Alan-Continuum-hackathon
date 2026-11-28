from typing import Annotated, Literal

from fastapi import APIRouter, Body, Header, Query

from app.dependencies import AudioTurnDep
from app.views.errors import error_responses
from app.views.voice import VoiceTurnView

# The speech worker's own limit: one utterance, 60 s at most.
MAX_AUDIO_BYTES = 10 * 1024 * 1024

router = APIRouter(prefix="/v1/voice", tags=["voice"])


# `def`, not `async def`: the speech worker and the turn engine are blocking calls.
@router.post(
    "/turn",
    response_model=VoiceTurnView,
    responses=error_responses(401, 422, 503),
)
def voice_turn(
    audio: Annotated[bytes, Body(media_type="audio/wav", min_length=1, max_length=MAX_AUDIO_BYTES)],
    service: AudioTurnDep,
    authorization: Annotated[str | None, Header()] = None,
    utterance_id: Annotated[
        str | None, Query(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    ] = None,
    language: Annotated[Literal["en", "fr"] | None, Query()] = None,
) -> VoiceTurnView:
    """One recording of the patient in; her words, the approved reply and its audio out."""
    # Before anything else: an unauthenticated caller must not reach the GPU or the model.
    identity = service.authenticate(authorization)
    return VoiceTurnView(**service.handle(identity, audio, utterance_id, language))
