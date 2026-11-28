"""Service-authorized event metadata ingestion. Speech is never retained."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enrollment_support import Contact, NotificationDelivery
from app.models.intake import MemberPreferences, ScreeningDecision
from app.models.member import Member
from app.models.voice import VoiceEvent, VoiceEventAction, VoiceSession
from app.services.pairing import new_id
from app.services.voice_turn import _screening
from app.views.voice_events import VoiceActionView, VoiceEventRequestView, VoiceEventResponseView


def _ingest(session: Session, body: VoiceEventRequestView) -> VoiceEventResponseView:
    if body.speaker != "patient":
        return VoiceEventResponseView(accepted=False, reject_code="speaker_not_patient")
    if body.source != "patient_microphone_stt":
        return VoiceEventResponseView(accepted=False, reject_code="not_patient_microphone")
    if not body.is_final:
        return VoiceEventResponseView(accepted=False, reject_code="partial_transcript")
    session.scalar(
        select(Member).where(Member.member_ref == body.participant_ref).with_for_update()
    )
    bound = session.scalar(
        select(VoiceSession).where(VoiceSession.session_id == body.session_id).with_for_update()
    )
    if (
        not bound
        or bound.member_ref != body.participant_ref
        or bound.status != "active"
        or bound.ended_at
    ):
        return VoiceEventResponseView(accepted=False, reject_code="session_not_bound_to_patient")
    decision = session.scalar(
        select(ScreeningDecision).where(
            ScreeningDecision.member_ref == body.participant_ref,
            ScreeningDecision.superseded_at.is_(None),
        )
    )
    if decision is None or decision.decision != "PASS":
        return VoiceEventResponseView(accepted=False, reject_code="participant_not_enrolled")
    previous = session.get(VoiceEvent, body.event_id)
    if previous:
        return replay(session, previous, body)
    _screening()
    from screening.voice import Sessions, process_event

    sessions = Sessions()
    sessions.open(body.session_id, body.participant_ref)
    outcome = process_event(
        body.model_dump(mode="json"), sessions, lambda ref: ref == body.participant_ref
    )
    if not outcome["accepted"]:
        return VoiceEventResponseView(accepted=False, reject_code=outcome["reject_code"])
    now = datetime.now(UTC)
    row = VoiceEvent(
        event_id=body.event_id,
        member_ref=body.participant_ref,
        session_id=body.session_id,
        schema_version=body.schema_version,
        event_type="patient_speech",
        timestamp=body.timestamp,
        is_final=True,
        speaker="patient",
        source=body.source,
        transcription_quality=body.transcription_quality,
        accepted=True,
        route=outcome["route"],
    )
    session.add(row)
    session.flush()
    actions = []
    for action in outcome["actions"]:
        if action["type"] != "telegram.notify":
            continue
        for role in action["to_roles"]:
            contact = session.scalar(
                select(Contact).where(
                    Contact.member_ref == body.participant_ref, Contact.role == role
                )
            )
            recipient_id = contact.contact_id if contact else role
            key = f'{body.participant_ref}|{body.event_id}|{recipient_id}|{action["kind"]}'
            prefs = session.get(MemberPreferences, body.participant_ref)
            authorized = can_queue(contact, prefs, action["kind"])
            status = "pending" if authorized else "not_authorized"
            session.add(
                VoiceEventAction(
                    action_id=new_id(now),
                    event_id=row.event_id,
                    action_type=action["kind"],
                    recipient_role=role,
                    status=status,
                    dedupe_key=key,
                )
            )
            if authorized:
                session.add(
                    NotificationDelivery(
                        delivery_id=new_id(now),
                        dedupe_key=key,
                        member_ref=body.participant_ref,
                        contact_id=contact.contact_id,
                        channel="telegram",
                        kind=action["kind"],
                        status="pending",
                    )
                )
            actions.append(
                VoiceActionView(action_type=action["kind"], recipient_role=role, status=status)
            )
    session.commit()
    return VoiceEventResponseView(
        accepted=True,
        route=row.route,
        actions=sorted(actions, key=lambda a: (a.recipient_role, a.action_type)),
    )


def replay(
    session: Session, previous: VoiceEvent, body: VoiceEventRequestView
) -> VoiceEventResponseView:
    if previous.member_ref != body.participant_ref or previous.session_id != body.session_id:
        return VoiceEventResponseView(accepted=False, reject_code="event_id_conflict")
    rows = session.scalars(
        select(VoiceEventAction)
        .where(VoiceEventAction.event_id == previous.event_id)
        .order_by(VoiceEventAction.recipient_role, VoiceEventAction.action_type)
    ).all()
    return VoiceEventResponseView(
        accepted=previous.accepted,
        route=previous.route,
        duplicate=True,
        actions=[
            VoiceActionView(
                action_type=r.action_type, recipient_role=r.recipient_role, status=r.status
            )
            for r in rows
        ],
    )


def ingest(session: Session, body: VoiceEventRequestView) -> VoiceEventResponseView:
    try:
        return _ingest(session, body)
    except IntegrityError:
        session.rollback()
        # Re-run authorization/session checks before a concurrent replay can return.
        if session.get(VoiceEvent, body.event_id) is None:
            raise
        return _ingest(session, body)


def can_queue(contact: Contact | None, prefs: MemberPreferences | None, kind: str) -> bool:
    scopes = {
        "callback_request": {"contact_request", "callback_request", "callback"},
        "health_notice": {"contact_request", "health_notice", "health"},
        "urgent_notice": {"urgent_notice", "urgent"},
        "contact_request": {"contact_request", "callback"},
    }
    return bool(
        prefs
        and prefs.notification_permission
        and contact
        and set(contact.sharing_scope) & scopes.get(kind, set())
        and contact.sharing_authorized
        and contact.uses_telegram
        and contact.recipient_opt_in
        and contact.bot_started_at
    )
