from fastapi import APIRouter

from app.dependencies import ClaimsDep, SessionDep
from app.services.state import StateService
from app.views.session import StateView
from app.views.state import StateUpdate

router = APIRouter(prefix="/v1", tags=["state"])


@router.get("/state", response_model=StateView)
def read_state(claims: ClaimsDep, db: SessionDep) -> StateView:
    return StateView.model_validate(StateService(db).get(claims))


@router.put("/state", response_model=StateView)
def write_state(claims: ClaimsDep, db: SessionDep, body: StateUpdate) -> StateView:
    return StateView.model_validate(
        StateService(db).update(claims, body.data, body.version)
    )
