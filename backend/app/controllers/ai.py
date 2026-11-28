from typing import Annotated

from fastapi import APIRouter, Header

from app.dependencies import SettingsDep, VoiceDatabaseSession, VoiceTurnDep
from app.services.voice_turn import ai_status
from app.views.ai import AiHealthView, ChatReplyView, ChatRequestView
from app.views.errors import error_responses

router = APIRouter(prefix="/v1/ai", tags=["ai"])


@router.get("/health", response_model=AiHealthView)
def ai_health(settings: SettingsDep) -> AiHealthView:
    """Whether the model gateway is configured and the turn engine is present. Sends nothing."""
    return AiHealthView(**ai_status(settings))


# `def`, not `async def`: the turn engine and an optional model call are blocking.
@router.post(
    "/chat",
    response_model=ChatReplyView,
    responses=error_responses(401, 422, 503),
)
def chat(
    body: ChatRequestView,
    service: VoiceTurnDep,
    database_session: VoiceDatabaseSession,
    authorization: Annotated[str | None, Header()] = None,
) -> ChatReplyView:
    """One patient utterance in; the approved reply and per-recipient action statuses out."""
    identity = service.authenticate(authorization, database_session)
    return ChatReplyView(**service.handle(identity, body, database_session))
