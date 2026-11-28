"""The profile the patient chose to save. Nothing here logs a value or a ref."""

import hashlib
import logging
from datetime import UTC, date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.models.intake import MemberPreferences, ScreeningDecision, VoiceHandoff
from app.models.member import Member, Profile
from app.services import enrollment, idempotency
from app.services.pairing import new_id
from app.views.handoff import HandoffView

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
    response = {"data": row.data, "updated_at": timestamp(row.updated_at)}
    decision = session.scalar(
        select(ScreeningDecision).where(
            ScreeningDecision.member_ref == member_ref, ScreeningDecision.superseded_at.is_(None)
        )
    )
    if decision:
        response["screening_decision"] = enrollment.summary(decision)
    return response


def replace(
    session: Session, member_ref: str, data: dict[str, Any], key: UUID | None
) -> dict[str, Any]:
    try:
        return _replace(session, member_ref, data, key)
    except IntegrityError:
        # A concurrent request inserted the same rows first; the second pass sees them.
        session.rollback()
        try:
            return _replace(session, member_ref, data, key)
        except IntegrityError:
            session.rollback()
            raise ConflictError(
                "Les contacts ne peuvent pas être enregistrés.", reason="profile_conflict"
            ) from None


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
    member.birth_date = date.fromisoformat(data["birth_date"]) if data.get("birth_date") else None
    member.updated_at = now
    session.add(member)
    session.flush()  # the profile row references the member row

    profile = session.get(Profile, member_ref) or Profile(member_ref=member_ref)
    profile.data = data
    profile.updated_at = now
    session.add(profile)

    response = {"data": data, "updated_at": timestamp(now)}
    decision = enrollment.write(session, member, data, now)
    response["screening_decision"] = decision
    if decision["decision"] == "PASS":
        _create_handoff(session, member_ref, data, now, decision["policy_version"])
    if key:
        idempotency.remember(session, member_ref, key, request_hash, response)
    session.commit()
    log.info("profile replaced")
    return response


def _create_handoff(
    session: Session, member_ref: str, data: dict[str, Any], now: datetime, policy_version: str
) -> None:
    """Create the reference-only handoff the voice worker will consume.

    The real profile has no structured medication/contact plan ids yet; the handoff
    needs references only, so derive stable ids from the member and profile version.
    """
    prefs = session.get(MemberPreferences, member_ref)
    checkin = (prefs.checkin_time_local or time(18)).strftime("%H:%M")
    update = (prefs.update_time_local or time(20)).strftime("%H:%M")
    digest = hashlib.sha256(
        f"{member_ref}|{data.get('intake_case', {}).get('submitted_at', '')}".encode()
    ).hexdigest()
    payload = HandoffView.model_validate(
        {
            "schema_version": "voice-handoff/1.0",
            "participant_ref": member_ref,
            "language": "fr",
            "time_zone": prefs.time_zone if prefs else "Europe/Paris",
            "checkin": {
                "methods": ["voice"],
                "checkin_time_local": checkin,
                "update_time_local": update,
                "reply_options": ["Oui", "Non"],
                "accessibility": (prefs.accessibility_aids if prefs else []) or [],
                "paused": prefs.paused if prefs else False,
            },
            "medication_plan_ref": f"medplan_{digest[:12]}",
            "contact_plan_ref": f"contactplan_{digest[12:24]}",
            "emergency": {"country": "FR", "numbers": ["15", "112"]},
            "voice_model": "kyutai/moshiko-pytorch-bf16",
            "policy_version": policy_version,
        }
    ).model_dump()
    session.add(
        VoiceHandoff(
            handoff_id=new_id(now),
            member_ref=member_ref,
            schema_version=payload["schema_version"],
            payload=payload,
            medication_plan_ref=payload["medication_plan_ref"],
            contact_plan_ref=payload["contact_plan_ref"],
        )
    )
    log.info("voice handoff created")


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
        member.birth_date = None
        member.updated_at = datetime.now(UTC).replace(microsecond=0)
        session.add(member)

    session.commit()
    log.info("profile deleted")
