"""The profile the patient chose to save. Nothing here logs a value or a ref."""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.member import Member, Profile
from app.services import idempotency

log = logging.getLogger("continuum.audit")


def timestamp(value: datetime) -> str:
    # A naive value comes from SQLite, which drops the timezone; everything is written in UTC.
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def get(session: Session, member_ref: str) -> dict[str, Any]:
    row = session.get(Profile, member_ref)
    if row is None:
        raise NotFoundError("Aucun profil enregistré.", reason="profile_not_found")
    return {"data": row.data, "updated_at": timestamp(row.updated_at)}


def replace(
    session: Session, member_ref: str, data: dict[str, Any], key: UUID | None
) -> dict[str, Any]:
    try:
        return _replace(session, member_ref, data, key)
    except IntegrityError:
        # A concurrent request inserted the same rows first; the second pass sees them.
        session.rollback()
        return _replace(session, member_ref, data, key)


def _replace(
    session: Session, member_ref: str, data: dict[str, Any], key: UUID | None
) -> dict[str, Any]:
    request_hash = idempotency.fingerprint("PUT profile", data)
    if key and (first := idempotency.replay(session, member_ref, key, request_hash)):
        return first

    now = datetime.now(UTC).replace(microsecond=0)
    member = session.get(Member, member_ref) or Member(member_ref=member_ref, created_at=now)
    member.display_name = data.get("display_name")
    member.birth_year = data.get("birth_year")
    member.updated_at = now
    session.add(member)
    session.flush()  # the profile row references the member row

    profile = session.get(Profile, member_ref) or Profile(member_ref=member_ref)
    profile.data = data
    profile.updated_at = now
    session.add(profile)

    response = {"data": data, "updated_at": timestamp(now)}
    if key:
        idempotency.remember(session, member_ref, key, request_hash, response)
    session.commit()
    log.info("profile replaced")
    return response


def delete(session: Session, member_ref: str) -> None:
    """Idempotent: deleting an already-deleted profile is still a success."""
    profile = session.get(Profile, member_ref)
    if profile is not None:
        session.delete(profile)

    # The member row duplicates display_name/birth_year; clear them too.
    member = session.get(Member, member_ref)
    if member is not None:
        member.display_name = None
        member.birth_year = None
        member.updated_at = datetime.now(UTC).replace(microsecond=0)
        session.add(member)

    session.commit()
    log.info("profile deleted")
