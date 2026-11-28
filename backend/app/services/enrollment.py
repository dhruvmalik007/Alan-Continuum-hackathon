"""Persist rule inputs and its deterministic decision inside the profile transaction."""

from datetime import datetime, time
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.enrollment_support import (
    CheckinInstance,
    Contact,
    Medication,
    MedicationOrder,
    MedicationOrderTime,
    NotificationDelivery,
)
from app.models.intake import (
    Consent,
    IntakeCase,
    MemberPreferences,
    ScreeningDecision,
    VoiceHandoff,
)
from app.models.member import Member
from app.services.pairing import new_id
from app.services.voice_turn import _screening


def summary(decision: ScreeningDecision) -> dict[str, str]:
    return {
        "decision": decision.decision,
        "reason_code": decision.reason,
        "policy_version": decision.policy_version,
    }


def write(session: Session, member: Member, data: dict[str, Any], now: datetime) -> dict[str, str]:
    _screening()
    from screening.intake import EligibilityInput, age_on, evaluate

    intake = data.get("intake_case") or {}
    consent = data.get("consent") or {}
    ref = member.member_ref
    previous = session.scalar(
        select(IntakeCase).where(IntakeCase.member_ref == ref, IntakeCase.superseded_at.is_(None))
    )
    version = previous.version + 1 if previous else 1
    if previous:
        previous.superseded_at = now
    session.execute(
        update(ScreeningDecision)
        .where(ScreeningDecision.member_ref == ref, ScreeningDecision.superseded_at.is_(None))
        .values(superseded_at=now)
    )
    session.execute(
        update(VoiceHandoff)
        .where(VoiceHandoff.member_ref == ref, VoiceHandoff.superseded_at.is_(None))
        .values(superseded_at=now)
    )
    session.flush()
    case = IntakeCase(
        intake_id=new_id(now),
        member_ref=ref,
        version=version,
        independence_status=intake.get("independence_status"),
        entered_by_role=intake.get("entered_by_role", "patient"),
        submitted_at=datetime.fromisoformat(intake["submitted_at"].replace("Z", "+00:00"))
        if intake
        else now,
        evidence_ref=intake.get("evidence_ref", "profile:declaration-missing"),
    )
    session.add(case)
    for kind in ("participation", "notification_permission"):
        consent_version = (
            session.scalar(
                select(func.max(Consent.version)).where(
                    Consent.member_ref == ref, Consent.kind == kind
                )
            )
            or 0
        ) + 1
        session.execute(
            update(Consent)
            .where(Consent.member_ref == ref, Consent.kind == kind, Consent.status == "current")
            .values(status="withdrawn", withdrawn_at=now)
        )
        granted = consent.get(kind, False)
        session.add(
            Consent(
                consent_id=new_id(now),
                member_ref=ref,
                kind=kind,
                status="current" if granted else "withdrawn",
                version=consent_version,
                granted_at=now if granted else None,
                withdrawn_at=None if granted else now,
                evidence_ref=case.evidence_ref,
            )
        )
    prefs = session.get(MemberPreferences, ref) or MemberPreferences(member_ref=ref)
    prefs.notification_permission = consent.get("notification_permission", False)
    session.add(prefs)
    supplied = {c["role"]: c for c in data.get("contacts", [])}
    existing = session.scalars(select(Contact).where(Contact.member_ref == ref)).all()
    by_role = {c.role: c for c in existing}
    for role, contact in by_role.items():
        if role not in supplied:
            session.delete(contact)
    for role, fields in supplied.items():
        contact = by_role.get(role) or Contact(contact_id=new_id(now), member_ref=ref, role=role)
        if contact.phone_e164 != fields["phone_e164"]:
            contact.recipient_opt_in = False
            contact.opted_in_at = None
            contact.bot_started_at = None
        for key, value in fields.items():
            setattr(contact, key, value)
        session.add(contact)
    old_medicines = select(Medication.medicine_id).where(Medication.member_ref == ref)
    session.execute(
        update(MedicationOrder)
        .where(
            MedicationOrder.medicine_id.in_(old_medicines), MedicationOrder.superseded_at.is_(None)
        )
        .values(superseded_at=now)
    )
    medicines = data.get("structured_medications")
    prefs.home_list_status = (
        "unknown" if medicines is None else "reconciled" if medicines else "explicitly_empty"
    )
    for fields in medicines or []:
        medicine = Medication(
            medicine_id=new_id(now),
            member_ref=ref,
            synthetic=True,
            generic_name=fields["generic_name"],
            strength_text=fields["strength_text"],
        )
        session.add(medicine)
        session.flush()
        for order_fields in fields["orders"]:
            order = MedicationOrder(
                order_id=new_id(now),
                medicine_id=medicine.medicine_id,
                frequency_type=order_fields["frequency_type"],
                times_per_day=order_fields.get("times_per_day"),
                quantity_value=order_fields["quantity_value"],
                quantity_unit=order_fields["quantity_unit"],
            )
            session.add(order)
            session.flush()
            for local_time in order_fields.get("local_times", []):
                session.add(
                    MedicationOrderTime(
                        order_id=order.order_id, local_time=time.fromisoformat(local_time)
                    )
                )
    birth = member.birth_date
    band = None
    age = age_on(birth.isoformat(), now.date().isoformat()) if birth else None
    if birth is None and member.birth_year:
        band = (now.year - member.birth_year - 1, now.year - member.birth_year)
    result = evaluate(
        EligibilityInput(
            age=age,
            age_band=band,
            consent_status="current" if consent.get("participation") else "withdrawn",
            independence_status=case.independence_status,
            entered_by_role=case.entered_by_role,
        ),
        evidence_refs=(case.evidence_ref,),
    )
    session.flush()
    decision = ScreeningDecision(
        decision_id=new_id(now),
        member_ref=ref,
        intake_id=case.intake_id,
        decision=result.decision,
        reason=result.reason_code,
        evidence_refs=list(result.evidence_refs),
        policy_version=result.policy_version,
        decided_at=now,
    )
    session.add(decision)
    if not result.passed:
        for model, statuses in (
            (CheckinInstance, ("planned", "failed")),
            (NotificationDelivery, ("pending", "failed")),
        ):
            session.execute(
                update(model)
                .where(model.member_ref == ref, model.status.in_(statuses))
                .values(status="invalidated", updated_at=now)
            )
    return summary(decision)
