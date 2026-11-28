from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.errors import ForbiddenError
from app.dependencies import AuthenticatedMember, SessionDep, SettingsDep
from app.services import pairing
from app.views.errors import error_responses
from app.views.pairing import PairingRequestView, PairingView

router = APIRouter(prefix="/v1/relatives", tags=["relatives"])


def require_pairing_member(subject: AuthenticatedMember, body: PairingRequestView) -> str:
    if subject != body.member_ref:
        raise ForbiddenError("Accès refusé.", reason="wrong_subject")
    return subject


@router.post("/pair", response_model=PairingView, responses=error_responses(401, 403, 422, 503))
def create_pairing(
    member_ref: Annotated[str, Depends(require_pairing_member)],
    settings: SettingsDep,
    session: SessionDep,
    response: Response,
) -> PairingView:
    response.headers["Cache-Control"] = "no-store"
    return pairing.pair(
        session,
        member_ref,
        settings.dev_auth_secret.get_secret_value(),
        settings.telegram_bot_username,
    )
