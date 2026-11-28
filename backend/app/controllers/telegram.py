from fastapi import APIRouter, Depends

from app.dependencies import RawBody, SessionDep, TelegramSenderDep, require_webhook_secret
from app.services import telegram_webhook
from app.views.errors import error_responses
from app.views.telegram import TelegramAckView

# No /v1 prefix: this is the exact path registered with Telegram's setWebhook.
router = APIRouter(prefix="/telegram", tags=["telegram"])


@router.post(
    "/webhook",
    response_model=TelegramAckView,
    dependencies=[Depends(require_webhook_secret)],
    responses=error_responses(403, 422, 503),
)
def receive_update(
    body: RawBody, session: SessionDep, sender: TelegramSenderDep
) -> TelegramAckView:
    telegram_webhook.handle_update(session, sender, body)
    return TelegramAckView(ok=True)
