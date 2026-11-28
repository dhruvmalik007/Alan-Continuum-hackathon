from fastapi import APIRouter, Depends

from app.dependencies import require_webhook_secret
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
def receive_update() -> TelegramAckView:
    return TelegramAckView(ok=True)
