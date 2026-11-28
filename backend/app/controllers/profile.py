from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header

from app.dependencies import MemberRef, SessionDep
from app.services import profiles
from app.views.errors import error_responses
from app.views.profile import ProfileDeleted, ProfileUpdate, ProfileView

router = APIRouter(prefix="/v1/members/{ref}/profile", tags=["profile"])

IdempotencyKeyHeader = Annotated[UUID | None, Header(alias="Idempotency-Key")]


# `ref` comes before `session` in each signature: authentication runs first.
@router.get(
    "",
    response_model=ProfileView,
    response_model_exclude_unset=True,
    responses=error_responses(401, 403, 404, 422, 503),
)
def read_profile(ref: MemberRef, session: SessionDep) -> ProfileView:
    return ProfileView.model_validate(profiles.get(session, ref), strict=False)


@router.put(
    "",
    response_model=ProfileView,
    response_model_exclude_unset=True,
    responses=error_responses(400, 401, 403, 409, 422, 503),
)
def replace_profile(
    ref: MemberRef,
    body: ProfileUpdate,
    session: SessionDep,
    idempotency_key: IdempotencyKeyHeader = None,
) -> ProfileView:
    """Replace, not merge: a field left out is cleared."""
    data = body.data.model_dump(exclude_unset=True, exclude_none=True)
    return ProfileView.model_validate(
        profiles.replace(session, ref, data, idempotency_key), strict=False
    )


@router.delete(
    "",
    response_model=ProfileDeleted,
    responses=error_responses(401, 403, 422, 503),
)
def delete_profile(ref: MemberRef, session: SessionDep) -> ProfileDeleted:
    """Idempotent: deleting an already-deleted profile is still 200."""
    profiles.delete(session, ref)
    return ProfileDeleted()
