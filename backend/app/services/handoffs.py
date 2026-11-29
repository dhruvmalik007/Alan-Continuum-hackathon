"""Read a current, validated handoff. No contact or medication payload is loaded."""

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.intake import ScreeningDecision, VoiceHandoff
from app.services.voice_turn import _screening
from app.views.handoff import HandoffView


def get(session: Session, member_ref: str) -> HandoffView:
    row = session.scalar(
        select(VoiceHandoff).where(
            VoiceHandoff.member_ref == member_ref, VoiceHandoff.superseded_at.is_(None)
        )
    )
    decision = session.scalar(
        select(ScreeningDecision).where(
            ScreeningDecision.member_ref == member_ref, ScreeningDecision.superseded_at.is_(None)
        )
    )
    if row is None or decision is None or decision.decision != "PASS":
        raise NotFoundError("Transmission indisponible.")
    try:
        payload = HandoffView.model_validate(row.payload)
    except ValidationError:
        raise NotFoundError("Transmission indisponible.") from None
    if (
        row.schema_version != payload.schema_version
        or payload.participant_ref != member_ref
        or payload.language not in _screening()[1].VOICE_LANGUAGES
        or "voice" not in payload.checkin.methods
        or payload.checkin.paused
    ):
        raise NotFoundError("Transmission indisponible.")
    return payload
