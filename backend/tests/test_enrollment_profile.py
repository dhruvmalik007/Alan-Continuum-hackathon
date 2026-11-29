"""Profile writes version and evaluate administrative enrollment atomically."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enrollment_support import Contact
from app.models.intake import (
    Consent,
    IntakeCase,
    MemberPreferences,
    ScreeningDecision,
    VoiceHandoff,
)
from app.models.member import Member

REF = "mem_7e039585"
URL = f"/v1/members/{REF}/profile"


def enrollment(**changes):
    return {
        "birth_date": "1946-01-01",
        "intake_case": {
            "independence_status": "independent",
            "entered_by_role": "caregiver",
            "submitted_at": "2026-11-28T12:00:00Z",
            "evidence_ref": "intake-form:test",
        },
        "consent": {"participation": True, "notification_permission": True},
    } | changes


def save(api, as_member, data, key=None):
    headers = as_member(REF)
    if key:
        headers["Idempotency-Key"] = key
    return api.put(URL, json={"data": data}, headers=headers)


def test_profile_persists_and_evaluates_enrollment(api, as_member, db_engine):
    response = save(api, as_member, enrollment())
    assert response.status_code == 200
    assert response.json()["screening_decision"]["decision"] == "PASS"
    with Session(db_engine) as session:
        assert session.get(Member, REF).birth_date == date(1946, 1, 1)
        case = session.scalar(select(IntakeCase))
        assert (case.version, case.independence_status, case.entered_by_role) == (
            1,
            "independent",
            "caregiver",
        )
        assert session.scalar(select(ScreeningDecision)).decision == "PASS"
        assert {c.kind for c in session.scalars(select(Consent))} == {
            "participation",
            "notification_permission",
        }
        assert session.get(MemberPreferences, REF).home_list_status == "unknown"


def test_edit_supersedes_intake_and_decision_and_versions_consent(api, as_member, db_engine):
    assert save(api, as_member, enrollment()).status_code == 200
    response = save(
        api,
        as_member,
        enrollment(consent={"participation": False, "notification_permission": False}),
    )
    assert response.status_code == 200
    assert response.json()["screening_decision"]["reason_code"] == "CONSENT_NOT_CURRENT"
    with Session(db_engine) as session:
        cases = session.scalars(select(IntakeCase).order_by(IntakeCase.version)).all()
        assert [c.version for c in cases] == [1, 2]
        assert cases[0].superseded_at and cases[1].superseded_at is None
        decisions = session.scalars(
            select(ScreeningDecision).where(ScreeningDecision.superseded_at.is_(None))
        ).all()
        assert [d.decision for d in decisions] == ["CANCEL"]
        assert len(session.scalars(select(Consent)).all()) == 4
        assert not session.scalars(select(Consent).where(Consent.status == "current")).all()


@pytest.mark.parametrize(
    "age,expected", [(69, "CANCEL"), (70, "PASS"), (100, "PASS"), (101, "CANCEL")]
)
def test_exact_age_limits(api, as_member, age, expected):
    today = datetime.now(UTC).date()
    born = today.replace(year=today.year - age).isoformat()
    response = save(api, as_member, enrollment(birth_date=born))
    assert response.json()["screening_decision"]["decision"] == expected


@pytest.mark.parametrize(
    "birth,expected",
    [
        ({}, "AGE_UNKNOWN"),
        ({"birth_year": datetime.now(UTC).year - 70}, "AGE_BAND_NOT_WITHIN_RANGE"),
    ],
)
def test_unknown_and_straddling_age_cancel(api, as_member, birth, expected):
    data = enrollment()
    del data["birth_date"]
    response = save(api, as_member, data | birth)
    assert response.json()["screening_decision"]["reason_code"] == expected


def test_replayed_profile_does_not_create_another_intake(api, as_member, db_engine):
    key = str(uuid4())
    first = save(api, as_member, enrollment(), key)
    assert save(api, as_member, enrollment(), key).json() == first.json()
    with Session(db_engine) as session:
        assert len(session.scalars(select(IntakeCase)).all()) == 1


def test_two_contacts_are_replaced_by_natural_key(api, as_member, db_engine):
    from app.models import Base

    contacts = [
        {
            "role": "family_member",
            "full_name": "Proche fictif",
            "relationship": "fille",
            "phone_e164": "+33639980001",
            "uses_telegram": True,
            "sharing_authorized": True,
        },
        {
            "role": "caregiver",
            "full_name": "Aidant fictif",
            "relationship": "aidant",
            "phone_e164": "+33639980002",
            "uses_telegram": False,
            "sharing_authorized": False,
        },
    ]
    response = save(api, as_member, enrollment(contacts=contacts))
    assert response.status_code == 200
    contacts[0]["full_name"] = "Autre proche fictif"
    assert save(api, as_member, enrollment(contacts=contacts)).status_code == 200
    with db_engine.connect() as connection:
        rows = connection.execute(select(Base.metadata.tables["contacts"])).mappings().all()
        assert len(rows) == 2
        assert {r["full_name"] for r in rows} == {"Autre proche fictif", "Aidant fictif"}


def test_cancel_invalidates_only_pending_work_for_this_member(api, as_member, db_engine):
    from app.models import Base

    assert save(api, as_member, enrollment()).status_code == 200
    assert save(api, as_member, enrollment(), key=None).status_code == 200
    with db_engine.begin() as connection:
        checkins = Base.metadata.tables["checkin_instances"]
        deliveries = Base.metadata.tables["notification_deliveries"]
        now = datetime.now(UTC)
        connection.execute(
            checkins.insert(),
            [
                dict(
                    checkin_id=str(i),
                    member_ref=REF,
                    local_date=date(2026, 11, 20 + i),
                    checkin_time_local=datetime.min.time(),
                    status=status,
                    attempts=0,
                    created_at=now,
                    updated_at=now,
                )
                for i, status in enumerate(("planned", "accepted", "failed"))
            ],
        )
        connection.execute(
            deliveries.insert(),
            [
                dict(
                    delivery_id=str(i),
                    dedupe_key=str(i),
                    member_ref=REF,
                    channel="telegram",
                    kind="evening",
                    status=status,
                    attempts=0,
                    created_at=now,
                    updated_at=now,
                )
                for i, status in enumerate(("pending", "failed", "sent", "delivery_unknown"))
            ],
        )
    response = save(
        api,
        as_member,
        enrollment(consent={"participation": False, "notification_permission": False}),
    )
    assert response.status_code == 200
    with db_engine.connect() as connection:
        assert connection.execute(
            select(checkins.c.status).order_by(checkins.c.checkin_id)
        ).scalars().all() == ["invalidated", "accepted", "invalidated"]
        assert connection.execute(
            select(deliveries.c.status).order_by(deliveries.c.delivery_id)
        ).scalars().all() == ["invalidated", "invalidated", "sent", "delivery_unknown"]


def test_structured_medications_require_synthetic_guard_and_persist_orders(
    api, as_member, db_engine
):
    from app.models import Base

    medicine = {
        "generic_name": "Fictif",
        "strength_text": "10 mg",
        "orders": [
            {
                "frequency_type": "scheduled",
                "times_per_day": 1,
                "quantity_value": 1,
                "quantity_unit": "comprime",
                "local_times": ["08:00"],
            }
        ],
    }
    response = save(
        api, as_member, enrollment(synthetic_demo=True, structured_medications=[medicine])
    )
    assert response.status_code == 200
    with db_engine.connect() as connection:
        meds = connection.execute(select(Base.metadata.tables["medications"])).mappings().all()
        assert len(meds) == 1 and meds[0]["synthetic"] is True
        assert meds[0]["generic_name"] == "Fictif"
        assert len(connection.execute(select(Base.metadata.tables["medication_orders"])).all()) == 1
    with Session(db_engine) as session:
        assert session.get(MemberPreferences, REF).home_list_status == "reconciled"
    assert save(api, as_member, enrollment(structured_medications=[medicine])).status_code == 422


def test_failed_transaction_keeps_the_previous_profile_and_enrollment(api, as_member, db_engine):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError

    first = save(api, as_member, enrollment()).json()

    def fail_write(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO screening_decisions"):
            raise OperationalError("test-only", {}, RuntimeError("fake database failure"))

    event.listen(db_engine, "before_cursor_execute", fail_write)
    try:
        response = save(
            api,
            as_member,
            enrollment(consent={"participation": False, "notification_permission": False}),
        )
        assert response.status_code == 503
    finally:
        event.remove(db_engine, "before_cursor_execute", fail_write)
    assert api.get(URL, headers=as_member(REF)).json() == first
    with Session(db_engine) as session:
        assert len(session.scalars(select(IntakeCase)).all()) == 1


@pytest.mark.parametrize(
    "change",
    [
        {
            "intake_case": {
                "independence_status": "independent",
                "entered_by_role": "model",
                "submitted_at": "2026-11-28T12:00:00Z",
                "evidence_ref": "fake",
            }
        },
        {"birth_date": "tomorrow"},
        {"birth_date": "2099-01-01"},
    ],
)
def test_invalid_enrollment_is_not_written(api, as_member, db_engine, change):
    assert save(api, as_member, enrollment(**change)).status_code == 422
    with Session(db_engine) as session:
        assert session.get(Member, REF) is None


def test_removing_a_contact_keeps_delivery_history_and_cancels_pending_work(
    api, as_member, db_engine
):
    from sqlalchemy import text

    from app.models.enrollment_support import Contact, NotificationDelivery

    if db_engine.dialect.name == "sqlite":
        with db_engine.connect() as connection:
            connection.execute(text("PRAGMA foreign_keys=ON"))
    contacts = [
        {
            "role": "family_member",
            "full_name": "Proche fictif",
            "relationship": "fille",
            "phone_e164": "+33639980001",
            "uses_telegram": True,
            "sharing_authorized": True,
        }
    ]
    assert save(api, as_member, enrollment(contacts=contacts)).status_code == 200
    with Session(db_engine) as session:
        contact_id = session.scalar(select(Contact.contact_id))
        session.add(
            NotificationDelivery(
                delivery_id="0" * 26,
                member_ref=REF,
                contact_id=contact_id,
                dedupe_key="fake-delivery",
                channel="telegram",
                kind="evening",
                status="pending",
            )
        )
        session.commit()
    response = save(
        api,
        as_member,
        enrollment(consent={"participation": False, "notification_permission": False}),
    )
    assert response.status_code == 200
    with Session(db_engine) as session:
        assert session.get(Contact, contact_id) is None
        delivery = session.get(NotificationDelivery, "0" * 26)
        assert delivery.status == "invalidated"
        assert delivery.contact_id is None


def test_contact_phone_can_be_shared_across_two_members(api, as_member, db_engine):
    contact = {
        "role": "family_member",
        "full_name": "Proche fictif",
        "relationship": "fille",
        "phone_e164": "+33639980001",
        "uses_telegram": True,
        "sharing_authorized": True,
    }
    assert save(api, as_member, enrollment(contacts=[contact])).status_code == 200
    other = "mem_00000002"
    response = api.put(
        f"/v1/members/{other}/profile",
        json={"data": enrollment(contacts=[contact])},
        headers=as_member(other),
    )
    assert response.status_code == 200
    with Session(db_engine) as session:
        assert session.get(Member, other) is not None
        contacts = session.scalars(
            select(Contact).where(Contact.phone_e164 == contact["phone_e164"])
        ).all()
        assert len(contacts) == 2
        assert {c.member_ref for c in contacts} == {REF, other}


def test_deleting_profile_clears_the_new_birth_date(api, as_member, db_engine):
    assert save(api, as_member, enrollment()).status_code == 200
    assert api.delete(URL, headers=as_member(REF)).status_code == 200
    with Session(db_engine) as session:
        assert session.get(Member, REF).birth_date is None


def test_pass_profile_creates_a_strict_voice_handoff(api, as_member, db_engine):
    response = save(api, as_member, enrollment())
    assert response.status_code == 200
    assert response.json()["screening_decision"]["decision"] == "PASS"
    with Session(db_engine) as session:
        row = session.scalar(select(VoiceHandoff).where(VoiceHandoff.superseded_at.is_(None)))
        assert row is not None
        assert row.member_ref == REF
        assert row.schema_version == "voice-handoff/1.0"
        assert row.payload["participant_ref"] == REF
        assert row.payload["checkin"]["methods"] == ["voice"]
        assert row.payload["medication_plan_ref"].startswith("medplan_")
        assert row.payload["contact_plan_ref"].startswith("contactplan_")
