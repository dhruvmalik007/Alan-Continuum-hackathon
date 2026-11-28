from fastapi import APIRouter

from app.dependencies import InternalService, SessionDep
from app.services import voice_events
from app.views.errors import error_responses
from app.views.voice_events import VoiceEventRequestView, VoiceEventResponseView

router = APIRouter(prefix="/v1/voice", tags=["voice"])


@router.post(
    "/events", response_model=VoiceEventResponseView, responses=error_responses(401, 422, 503)
)
def ingest_event(
    service: InternalService, body: VoiceEventRequestView, session: SessionDep
) -> VoiceEventResponseView:
    return voice_events.ingest(session, body)
