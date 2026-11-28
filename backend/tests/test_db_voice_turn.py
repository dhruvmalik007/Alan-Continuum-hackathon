"""Configured chat uses only fresh, scoped database state; offline traces remain covered."""

import pytest
from sqlalchemy.orm import Session
from test_ai_chat import SECRET, say

from scripts.seed_demo import seed_demo


@pytest.fixture
def db_voice(make_client, db_engine, monkeypatch):
    with Session(db_engine) as session:
        seed_demo(session)
    client = make_client(
        VOICE_DEMO_SECRET=SECRET, DATABASE_URL="postgresql+psycopg://fake:fake@localhost/fake"
    )
    monkeypatch.setattr(client.app.state.database, "_engine", db_engine)
    return client


def test_configured_chat_uses_the_database_medication_state(db_voice):
    response = say(db_voice, "What time is my evening medicine?", "db-1")
    assert response.status_code == 200
    assert response.json()["route"] == "medication_unknown"
    assert "confirmed medicine schedule" in response.json()["reply"]


def test_chat_reads_current_contacts_instead_of_demo_relationships(db_voice, db_engine):
    from sqlalchemy import select

    from app.models.enrollment_support import Contact
    from app.services.voice_turn import participant_ref

    with Session(db_engine) as session:
        row = session.scalar(
            select(Contact).where(
                Contact.member_ref == participant_ref("DEMO-001"), Contact.role == "family_member"
            )
        )
        row.relationship = "brother"
        row.full_name = "Fictive Brother"
        session.commit()
    response = say(db_voice, "Could my brother call me?", "db-contact")
    assert response.status_code == 200
    assert response.json()["route"] == "callback_request"
    assert response.json()["actions"][0]["recipient"] == "your brother"
    assert response.json()["actions"][0]["status"] == "not_authorized"


def test_chat_loads_only_this_members_current_verified_synthetic_orders(db_voice, db_engine):
    from datetime import time

    from app.models.enrollment_support import Medication, MedicationOrder, MedicationOrderTime
    from app.models.intake import MemberPreferences
    from app.services.voice_turn import participant_ref

    ref = participant_ref("DEMO-001")
    with Session(db_engine) as session:
        session.get(MemberPreferences, ref).home_list_status = "reconciled"
        for i, owner in enumerate((ref, participant_ref("DEMO-002"))):
            session.add(
                Medication(
                    medicine_id=f"medicine-{i}",
                    member_ref=owner,
                    generic_name="Fictif-A" if i == 0 else "PRIVATE-OTHER-MEMBER",
                    strength_text="10 mg",
                    synthetic=True,
                )
            )
            session.flush()
            session.add(
                MedicationOrder(
                    order_id=f"order-{i}",
                    medicine_id=f"medicine-{i}",
                    frequency_type="scheduled",
                    times_per_day=1,
                    quantity_value=1,
                    quantity_unit="tablet",
                    verification_status="verified",
                )
            )
            session.flush()
            session.add(MedicationOrderTime(order_id=f"order-{i}", local_time=time(18)))
        session.commit()
    response = say(db_voice, "What time is my evening medicine?", "db-med")
    assert response.status_code == 200
    assert "Fictif-A at 18:00" in response.json()["reply"]
    assert "PRIVATE-OTHER-MEMBER" not in response.text
    with Session(db_engine) as session:
        session.get(MedicationOrder, "order-0").verification_status = "needs_verification"
        session.commit()
    again = say(db_voice, "What time is my evening medicine?", "db-med-fresh")
    assert "Fictif-A at 18:00" not in again.json()["reply"]


def test_database_failure_returns_503_rolls_back_and_never_falls_back_to_fixture(
    db_voice, db_engine, caplog
):
    from sqlalchemy import event, func, select
    from sqlalchemy.exc import OperationalError

    from app.models.voice import VoiceSession

    def fail_contacts(connection, cursor, statement, parameters, context, executemany):
        if "FROM contacts" in statement:
            raise OperationalError("private-marker", {}, RuntimeError("private-marker"))

    event.listen(db_engine, "before_cursor_execute", fail_contacts)
    try:
        response = say(db_voice, "What time is my evening medicine?", "db-failure")
        assert response.status_code == 503
        assert response.json()["reason"] == "database_unavailable"
    finally:
        event.remove(db_engine, "before_cursor_execute", fail_contacts)
    assert "private-marker" not in response.text
    assert "private-marker" not in caplog.text
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(VoiceSession)) == 0
    recovered = say(db_voice, "What time is my evening medicine?", "db-failure")
    assert recovered.status_code == 200
    assert recovered.json()["route"] == "medication_unknown"
    assert recovered.json()["duplicate"] is False


def test_configured_chat_does_not_construct_the_demo_world(db_voice, monkeypatch):
    from app.services.voice_turn import _screening

    def refuse_fixture(*args, **kwargs):
        raise AssertionError("Configured chat constructed a fixture world")

    monkeypatch.setattr(_screening()[0], "World", refuse_fixture)
    assert say(db_voice, "What time is my evening medicine?", "no-fixture").status_code == 200


def test_cancellation_revokes_an_existing_demo_token_and_cached_reply(db_voice, db_engine):
    from sqlalchemy import select

    from app.models.intake import ScreeningDecision
    from app.services.voice_turn import participant_ref

    assert say(db_voice, "hello", "same").status_code == 200
    with Session(db_engine) as session:
        decision = session.scalar(
            select(ScreeningDecision).where(
                ScreeningDecision.member_ref == participant_ref("DEMO-001")
            )
        )
        decision.decision = "CANCEL"
        session.commit()
    assert say(db_voice, "hello", "same").status_code == 401


def test_missing_or_paused_handoff_is_unavailable(db_voice, db_engine):
    from sqlalchemy import select

    from app.models.intake import VoiceHandoff
    from app.services.voice_turn import participant_ref

    with Session(db_engine) as session:
        row = session.scalar(
            select(VoiceHandoff).where(VoiceHandoff.member_ref == participant_ref("DEMO-001"))
        )
        payload = dict(row.payload)
        payload["checkin"] = payload["checkin"] | {"paused": True}
        row.payload = payload
        session.commit()
    response = say(db_voice, "hello", "paused")
    assert (response.status_code, response.json()["reason"]) == (503, "handoff_not_ready")


def test_failed_database_commit_does_not_cache_a_successful_reply(db_voice, db_engine):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError

    def fail_commit(connection):
        raise OperationalError("test-only", {}, RuntimeError("fake commit failure"))

    event.listen(db_engine, "commit", fail_commit)
    try:
        response = say(db_voice, "hello", "failed-commit")
        assert response.status_code == 503
    finally:
        event.remove(db_engine, "commit", fail_commit)
    recovered = say(db_voice, "hello", "failed-commit")
    assert recovered.status_code == 200
    assert recovered.json()["duplicate"] is False
