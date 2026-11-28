"""A single-member database snapshot for the existing turn rules; no demo fixtures."""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ServiceUnavailableError
from app.models.enrollment_support import Contact, Medication, MedicationOrder, MedicationOrderTime
from app.models.intake import MemberPreferences
from app.models.member import Member
from app.models.voice import VoiceSession
from app.services import handoffs
from app.services.voice_turn import _screening


class DatabaseWorld:
    def __init__(self, session: Session, ref: str, session_id: str, now: datetime) -> None:
        _screening()
        from screening.contacts import readiness
        from screening.evening import DryRunCheckin, DryRunTelegram, EveningEngine, build_plan
        from screening.voice import Sessions

        member = session.scalar(select(Member).where(Member.member_ref == ref).with_for_update())
        try:
            handoff = handoffs.get(session, ref)
        except NotFoundError:
            raise ServiceUnavailableError(
                "Transmission vocale indisponible.", reason="handoff_not_ready"
            ) from None
        prefs = session.get(MemberPreferences, ref)
        if member is None or prefs is None or prefs.paused:
            raise ServiceUnavailableError(
                "Transmission vocale indisponible.", reason="handoff_not_ready"
            )
        bound = session.get(VoiceSession, session_id)
        if bound is None:
            bound = VoiceSession(
                session_id=session_id,
                member_ref=ref,
                model_id=handoff.voice_model,
                deployment_version=handoff.policy_version,
                started_at=now,
                status="active",
            )
            session.add(bound)
            session.flush()
        if bound.member_ref != ref or bound.status != "active" or bound.ended_at:
            raise ServiceUnavailableError(
                "Session vocale indisponible.", reason="voice_session_closed"
            )
        contacts = session.scalars(
            select(Contact).where(Contact.member_ref == ref).order_by(Contact.role)
        ).all()
        record = {
            "participant_id": ref,
            "identity": {
                "preferred_name": member.display_name or "The patient",
                "language": handoff.language,
                "time_zone": handoff.time_zone,
                "accessibility_aids": handoff.checkin.accessibility,
            },
            "preferences": {
                "paused": prefs.paused,
                "checkin_methods": handoff.checkin.methods,
                "checkin_time_local": handoff.checkin.checkin_time_local,
                "update_time_local": handoff.checkin.update_time_local,
            },
            "consent": {"notification_permission": {"granted": prefs.notification_permission}},
            "contacts": [
                {
                    "contact_id": c.contact_id,
                    "role": c.role,
                    "full_name": c.full_name,
                    "relationship": c.relationship,
                    "phone_e164": c.phone_e164,
                    "uses_telegram": c.uses_telegram,
                    "patient_sharing_authorization": {
                        "authorized": c.sharing_authorized,
                        "scope": c.sharing_scope,
                    },
                    "recipient_opt_in": {"opted_in": c.recipient_opt_in},
                    "bot_started_at": c.bot_started_at.isoformat() if c.bot_started_at else None,
                    # Contact flags do not prove a private binding. No fake chat ref is made.
                    "chat_binding": None,
                }
                for c in contacts
            ],
            "medications": _medications(session, ref, prefs.home_list_status),
            "intake_notes": [],
        }
        self.ref = ref
        self._record = record
        self.refs = {ref: ref}
        self.by_ref = {ref: ref}
        self.sessions = Sessions()
        self.sessions.open(session_id, ref)
        self.demo = {"participants": [record]}
        self.telegram = DryRunTelegram()
        plan = build_plan(record, True, readiness(record, True), ref)
        self.engine = EveningEngine(
            lambda: [plan],
            DryRunCheckin(),
            self.telegram,
            session_ok=self.sessions.bound_to_patient,
        )

    def record(self, pid: str) -> dict[str, Any]:
        if pid != self.ref:
            raise NotFoundError("Membre introuvable.")
        return self._record

    def is_enrolled(self, ref: str) -> bool:
        return ref == self.ref


def _medications(session: Session, ref: str, status: str) -> dict[str, Any]:
    rows = session.execute(
        select(Medication, MedicationOrder)
        .join(MedicationOrder, MedicationOrder.medicine_id == Medication.medicine_id)
        .where(
            Medication.member_ref == ref,
            Medication.synthetic.is_(True),
            MedicationOrder.superseded_at.is_(None),
        )
        .order_by(MedicationOrder.order_id)
    ).all()
    home = []
    for medicine, order in rows:
        times = session.scalars(
            select(MedicationOrderTime.local_time)
            .where(MedicationOrderTime.order_id == order.order_id)
            .order_by(MedicationOrderTime.local_time)
        ).all()
        home.append(
            {
                "medicine_id": medicine.medicine_id,
                "generic_name": medicine.generic_name,
                "strength": {"text": medicine.strength_text},
                "frequency": {"type": order.frequency_type, "times_per_day": order.times_per_day},
                "quantity_per_intake": {"value": order.quantity_value, "unit": order.quantity_unit},
                "local_times": [t.strftime("%H:%M") for t in times],
                "source": {
                    "type": "structured_order"
                    if order.verification_status == "verified"
                    else "unverified_order",
                    "ref": f"order:{order.order_id}",
                },
                "active_from": order.created_at.date().isoformat(),
                "active_to": None,
            }
        )
    return {"home_list_status": status, "home": home}
