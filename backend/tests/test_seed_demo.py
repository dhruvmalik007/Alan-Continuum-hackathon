"""The enrollment demo is deterministic, synthetic and safe to rerun."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.intake import IntakeCase, ScreeningDecision, VoiceHandoff
from app.models.member import Member
from scripts.seed_demo import seed_demo


def test_seed_creates_ten_members_with_seven_pass_three_cancel_and_no_duplicates(db_engine):
    with Session(db_engine) as session:
        first = seed_demo(session)
        ids = set(session.scalars(select(IntakeCase.intake_id)))
        second = seed_demo(session)
        assert first == second == {"participants": 10, "PASS": 7, "CANCEL": 3, "handoffs": 7}
        assert session.scalar(select(func.count()).select_from(Member)) == 10
        assert session.scalar(select(func.count()).select_from(ScreeningDecision)) == 10
        assert session.scalar(select(func.count()).select_from(VoiceHandoff)) == 7
        assert set(session.scalars(select(IntakeCase.intake_id))) == ids


SEEDED_TABLES = {
    "members": 10,
    "member_preferences": 10,
    "intake_cases": 10,
    "consents": 20,
    "screening_decisions": 10,
    "voice_handoffs": 7,
    "contacts": 20,
}


def test_every_seeded_row_is_explicitly_synthetic(db_engine):
    from app.models import Base

    with Session(db_engine) as session:
        seed_demo(session)
        for name, count in SEEDED_TABLES.items():
            table = Base.metadata.tables[name]
            assert "synthetic" in table.c, name
            flags = session.scalars(select(table.c.synthetic)).all()
            assert len(flags) == count
            assert all(flag is True for flag in flags), name


def test_seed_refuses_a_non_synthetic_collision_without_changing_any_rows(db_engine):
    from datetime import UTC, datetime

    import pytest

    from app.core.errors import ConflictError
    from app.services.voice_turn import _screening

    ref = _screening()[1].participant_ref("DEMO-010")
    now = datetime.now(UTC)
    with Session(db_engine) as session:
        session.add(
            Member(
                member_ref=ref,
                display_name="Existing made-up member",
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()
        with pytest.raises(ConflictError):
            seed_demo(session)
        assert session.scalar(select(func.count()).select_from(Member)) == 1
        assert session.scalar(select(func.count()).select_from(IntakeCase)) == 0
        assert session.get(Member, ref).display_name == "Existing made-up member"


def test_seeded_handoffs_are_available_only_for_the_seven_pass_members(api, db_engine):
    from app.core.config import Settings
    from app.dependencies import get_settings

    secret = "fake-service-token-for-seed-0123456789"
    api.app.dependency_overrides[get_settings] = lambda: Settings(internal_api_token=secret)
    with Session(db_engine) as session:
        seed_demo(session)
        decisions = session.scalars(select(ScreeningDecision)).all()
    for decision in decisions:
        response = api.get(
            f"/v1/internal/members/{decision.member_ref}/handoff",
            headers={"X-Internal-Api-Token": secret},
        )
        assert response.status_code == (200 if decision.decision == "PASS" else 404)
        if response.status_code == 200:
            assert response.json()["participant_ref"] == decision.member_ref


def test_seed_failure_rolls_back_the_entire_cohort(db_engine):
    import pytest
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError

    def fail_handoff(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO voice_handoffs"):
            raise OperationalError("test-only", {}, RuntimeError("fake database failure"))

    event.listen(db_engine, "before_cursor_execute", fail_handoff)
    try:
        with Session(db_engine) as session:
            with pytest.raises(OperationalError):
                seed_demo(session)
    finally:
        event.remove(db_engine, "before_cursor_execute", fail_handoff)
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(Member)) == 0
        assert session.scalar(select(func.count()).select_from(IntakeCase)) == 0


def test_shared_caregiver_is_seeded_for_both_members(db_engine):
    from app.models.enrollment_support import Contact
    from app.services.voice_turn import _screening

    participants = _screening()[1]
    refs = {participants.participant_ref(pid) for pid in ("DEMO-001", "DEMO-010")}
    with Session(db_engine) as session:
        seed_demo(session)
        shared = session.scalars(
            select(Contact).where(Contact.full_name == "Nadia Benali")
        ).all()
        assert len(shared) == 2
        assert {c.member_ref for c in shared} == refs
        assert len({c.phone_e164 for c in shared}) == 1
