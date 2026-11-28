from fastapi import APIRouter, Response, status

from app.dependencies import ClaimsDep, SessionDep
from app.services.session import SessionBundle, SessionService
from app.views.session import (
    MeView,
    SessionRecordView,
    SessionSyncRequest,
    SessionView,
    StateView,
    UserView,
)

router = APIRouter(prefix="/v1", tags=["session"])


def _view(bundle: SessionBundle) -> SessionView:
    return SessionView(
        user=UserView.model_validate(bundle.user),
        session=SessionRecordView.model_validate(bundle.session),
        state=StateView.model_validate(bundle.state),
    )


@router.post("/session", response_model=SessionView)
def sync_session(
    claims: ClaimsDep,
    db: SessionDep,
    body: SessionSyncRequest | None = None,
) -> SessionView:
    payload = body or SessionSyncRequest()
    bundle = SessionService(db).sync(claims, payload.member_ref, payload.display_name)
    return _view(bundle)


@router.get("/session", response_model=SessionView)
def read_session(claims: ClaimsDep, db: SessionDep) -> SessionView:
    return _view(SessionService(db).get(claims))


@router.delete(
    "/session", status_code=status.HTTP_204_NO_CONTENT, response_class=Response
)
def revoke_session(claims: ClaimsDep, db: SessionDep) -> Response:
    SessionService(db).revoke(claims)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MeView)
def me(claims: ClaimsDep, db: SessionDep) -> MeView:
    bundle = SessionService(db).get(claims)
    return MeView(
        user=UserView.model_validate(bundle.user),
        state_version=bundle.state.version,
    )
