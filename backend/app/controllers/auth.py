from fastapi import APIRouter, Depends, Response

from app.dependencies import SettingsDep, require_dev_auth
from app.services import tokens
from app.views.auth import DevTokenRequest, DevTokenView
from app.views.errors import error_responses

router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post(
    "/dev",
    response_model=DevTokenView,
    dependencies=[Depends(require_dev_auth)],
    responses=error_responses(400, 404, 422),
)
def mint_dev_token(
    body: DevTokenRequest, settings: SettingsDep, response: Response
) -> DevTokenView:
    """Hackathon only: no proof of identity. Off unless DEV_AUTH_ENABLED=1."""
    response.headers["Cache-Control"] = "no-store"
    token = tokens.mint(body.ref, settings.dev_auth_secret.get_secret_value())
    return DevTokenView(token=token, expires_in=tokens.LIFETIME_SECONDS)
