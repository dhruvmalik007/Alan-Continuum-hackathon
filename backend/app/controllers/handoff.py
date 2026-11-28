from fastapi import APIRouter

from app.dependencies import InternalService, SessionDep
from app.services import handoffs
from app.views.errors import error_responses
from app.views.handoff import HandoffView

router = APIRouter(prefix="/v1/internal/members", tags=["internal"])


@router.get(
    "/{ref}/handoff", response_model=HandoffView, responses=error_responses(401, 404, 422, 503)
)
def read_handoff(ref: str, service: InternalService, session: SessionDep) -> HandoffView:
    return handoffs.get(session, ref)
