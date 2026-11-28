from typing import Annotated

from fastapi import APIRouter, Header

from app.dependencies import SettingsDep, VoiceTurnDep
from app.services.voice_turn import ai_status
from app.views.ai import AiHealthView, ChatReplyView, ChatRequestView

router = APIRouter(prefix="/v1/ai", tags=["ai"])


@router.get("/health", response_model=AiHealthView)
def ai_health(settings: SettingsDep) -> AiHealthView:
    """Whether the model gateway is configured and the turn engine is present. Sends nothing."""
    return AiHealthView(**ai_status(settings))


# `def`, not `async def`: the turn engine and an optional model call are blocking.
@router.post(
    "/chat",
    response_model=ChatReplyView,
    responses={
        401: {"description": "No valid patient session token"},
        503: {"description": "Not configured"},
    },
)
def chat(
    body: ChatRequestView,
    service: VoiceTurnDep,
    authorization: Annotated[str | None, Header()] = None,
) -> ChatReplyView:
    """One patient utterance in; the approved reply and per-recipient action statuses out."""
    identity = service.authenticate(authorization)
    return ChatReplyView(**service.handle(identity, body))
