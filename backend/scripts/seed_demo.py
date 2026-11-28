"""Seed the fixed fictional enrollment cohort; never call an external service.

Run from backend/: python -m scripts.seed_demo. Migrations must already be applied.
The supplied session belongs to this script; a successful seed commits it.
"""

import logging
from datetime import UTC, date, datetime, time

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Database
from app.core.errors import ConflictError
from app.models import Base
from app.models.intake import MemberPreferences, ScreeningDecision, VoiceHandoff
from app.models.member import Member
from app.services import enrollment
from app.services.pairing import new_id
from app.services.voice_turn import _screening
from app.views.handoff import HandoffView


def seed_demo(session: Session) -> dict[str, int]:
    _, pipeline, _ = _screening()
    from screening import REFERENCE_DATE
    from screening.demo import build_demo

    records = build_demo()["participants"]
    refs = [pipeline.participant_ref(r["participant_id"]) for r in records]
    now = datetime.fromisoformat(REFERENCE_DATE).replace(tzinfo=UTC)
    existing = session.scalars(select(Member).where(Member.member_ref.in_(refs))).all()
    if any(not member.synthetic for member in existing):
        raise ConflictError(
            "Le seed ne peut pas modifier un membre non synthétique.", reason="seed_collision"
        )
    with session.begin_nested():
        for record, ref in zip(records, refs, strict=True):
            if session.get(Member, ref) is not None:
                continue
            identity, intake, consent = record["identity"], record["intake_case"], record["consent"]
            member = Member(
                member_ref=ref,
                display_name=identity["preferred_name"],
                birth_date=date.fromisoformat(identity["birth_date"]),
                created_at=now,
                updated_at=now,
            )
            session.add(member)
            session.flush()
            data = {
                "intake_case": {
                    k: intake[k]
                    for k in (
                        "independence_status",
                        "entered_by_role",
                        "submitted_at",
                        "evidence_ref",
                    )
                },
                "consent": {
                    "participation": consent["participation"]["status"] == "current",
                    "notification_permission": consent["notification_permission"]["granted"],
                },
                "contacts": [
                    {
                        "role": c["role"],
                        "full_name": c["full_name"],
                        "relationship": c["relationship"],
                        "phone_e164": c["phone_e164"],
                        "uses_telegram": c["uses_telegram"],
                        "sharing_authorized": c["patient_sharing_authorization"]["authorized"],
                        "sharing_scope": c["patient_sharing_authorization"]["scope"],
                    }
                    for c in record["contacts"]
                ],
            }
            decision = enrollment.write(session, member, data, now)
            prefs = session.get(MemberPreferences, ref)
            prefs.language = identity["language"]
            prefs.time_zone = identity["time_zone"]
            prefs.checkin_time_local = time.fromisoformat(
                record["preferences"]["checkin_time_local"]
            )
            prefs.update_time_local = time.fromisoformat(record["preferences"]["update_time_local"])
            prefs.accessibility_aids = identity["accessibility_aids"]
            if pipeline.voice_ready(record, decision["decision"] == "PASS"):
                payload = HandoffView.model_validate(
                    pipeline.handoff({"participant_ref": ref, "record": record})
                ).model_dump()
                session.add(
                    VoiceHandoff(
                        handoff_id=new_id(now),
                        member_ref=ref,
                        schema_version=payload["schema_version"],
                        payload=payload,
                        medication_plan_ref=payload["medication_plan_ref"],
                        contact_plan_ref=payload["contact_plan_ref"],
                    )
                )
            session.flush()
            for name in (
                "members",
                "member_preferences",
                "intake_cases",
                "consents",
                "screening_decisions",
                "voice_handoffs",
                "contacts",
            ):
                table = Base.metadata.tables[name]
                session.execute(
                    update(table).where(table.c.member_ref == ref).values(synthetic=True)
                )
        session.flush()
    session.commit()
    decisions = session.scalars(
        select(ScreeningDecision.decision).where(
            ScreeningDecision.member_ref.in_(refs), ScreeningDecision.superseded_at.is_(None)
        )
    ).all()
    return {
        "participants": len(refs),
        "PASS": decisions.count("PASS"),
        "CANCEL": decisions.count("CANCEL"),
        "handoffs": len(
            session.scalars(
                select(VoiceHandoff).where(
                    VoiceHandoff.member_ref.in_(refs), VoiceHandoff.superseded_at.is_(None)
                )
            ).all()
        ),
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    if settings.database_url is None:
        logging.getLogger("continuum.seed").error("DATABASE_URL is not set; nothing seeded")
        return 1
    database = Database(settings.database_url.get_secret_value())
    with database.session() as session:
        counts = seed_demo(session)
    logging.getLogger("continuum.seed").info("Synthetic enrollment seed: %s", counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
