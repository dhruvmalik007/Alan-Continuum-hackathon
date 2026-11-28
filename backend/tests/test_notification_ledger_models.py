"""The notification ledger records codes and references, never message text or health data."""

from datetime import date, time

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_telegram_models import FIELDS as TELEGRAM_FIELDS
from test_telegram_models import NOW, OTHER, REF
from test_telegram_models import add as add_telegram

from app.models import Base, CheckinInstance, NotificationDelivery

FIELDS = {
    "notification_deliveries": (
        "delivery_id dedupe_key member_ref contact_id channel kind status attempts "
        "last_error_code message_ref sent_at edited_at created_at updated_at"
    ),
    "delivery_attempts": (
        "attempt_id delivery_id attempt_no started_at finished_at outcome error_code"
    ),
    "checkin_instances": (
        "checkin_id member_ref local_date checkin_time_local status attempts sent_at "
        "reply_choice reply_at incident created_at updated_at"
    ),
}
CLINICAL_WORDS = (
    "symptom",
    "medication",
    "transcript",
    "message_text",
    "body",
    "diagnosis",
    "dose",
    "audio",
)


def test_the_six_telegram_tables_have_only_the_reviewed_administrative_fields():
    reviewed = TELEGRAM_FIELDS | FIELDS
    assert len(reviewed) == 6
    for name, fields in reviewed.items():
        assert name in Base.metadata.tables
        assert set(Base.metadata.tables[name].columns.keys()) == set(fields.split())


def test_no_telegram_table_has_a_clinical_or_free_text_column():
    for name in TELEGRAM_FIELDS | FIELDS:
        for column in Base.metadata.tables[name].columns.keys():
            assert not any(word in column for word in CLINICAL_WORDS), (name, column)


def values(name):
    return {
        "notification_deliveries": {
            "delivery_id": "D" * 26,
            "dedupe_key": "checkin:mem_00000001:2026-11-28",
            "member_ref": REF,
            "contact_id": "A" * 26,
            "channel": "telegram",
            "kind": "checkin_missed",
            "status": "pending",
            "attempts": 0,
            "created_at": NOW,
        },
        "delivery_attempts": {
            "attempt_id": "E" * 26,
            "delivery_id": "D" * 26,
            "attempt_no": 1,
            "started_at": NOW,
            "outcome": "sent",
        },
        "checkin_instances": {
            "checkin_id": "F" * 26,
            "member_ref": REF,
            "local_date": date(2026, 11, 28),
            "checkin_time_local": time(18),
            "status": "planned",
            "attempts": 0,
        },
    }[name]


@pytest.fixture
def connection(db_engine):
    with db_engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
        for ref in (REF, OTHER):
            conn.execute(
                insert(Base.metadata.tables["members"]),
                {"member_ref": ref, "created_at": NOW, "updated_at": NOW},
            )
        yield conn
        conn.rollback()


@pytest.fixture
def contact_connection(connection):
    add_telegram(connection, "contacts")
    return connection


def add(conn, name, **change):
    conn.execute(insert(Base.metadata.tables[name]), values(name) | change)


@pytest.fixture
def delivery(contact_connection):
    add(contact_connection, "notification_deliveries")
    return contact_connection


def test_valid_ledger_rows_are_accepted(delivery):
    add(delivery, "delivery_attempts")
    add(delivery, "checkin_instances", incident={"kind": "no_reply"})


@pytest.mark.parametrize(
    "status",
    ["pending", "sent", "failed", "skipped_unauthorized", "invalidated", "delivery_unknown"],
)
def test_every_delivery_status_of_the_state_machine_is_accepted(contact_connection, status):
    add(contact_connection, "notification_deliveries", status=status)


@pytest.mark.parametrize("status", ["queued", "SENT", "delivered", ""])
def test_database_rejects_an_unknown_delivery_status(contact_connection, status):
    with pytest.raises(IntegrityError):
        add(contact_connection, "notification_deliveries", status=status)


def test_a_dedupe_key_is_used_by_one_delivery_only(delivery):
    with pytest.raises(IntegrityError):
        add(delivery, "notification_deliveries", delivery_id="G" * 26)


@pytest.mark.parametrize("change", [{"member_ref": "mem_unknown0"}, {"contact_id": "Z" * 26}])
def test_a_delivery_needs_an_existing_member_and_contact(contact_connection, change):
    with pytest.raises(IntegrityError):
        add(contact_connection, "notification_deliveries", **change)


def test_attempt_numbers_are_unique_per_delivery(delivery):
    add(delivery, "delivery_attempts")
    add(delivery, "delivery_attempts", attempt_id="G" * 26, attempt_no=2)
    with pytest.raises(IntegrityError):
        add(delivery, "delivery_attempts", attempt_id="H" * 26)


def test_an_attempt_needs_an_existing_delivery(connection):
    with pytest.raises(IntegrityError):
        add(connection, "delivery_attempts")


def test_the_ledger_has_indexes_for_the_member_and_the_sweeper_queries():
    indexes = {
        index.name: [column.name for column in index.columns]
        for index in Base.metadata.tables["notification_deliveries"].indexes
    }
    assert indexes["ix_notification_deliveries_member_ref_status"] == ["member_ref", "status"]
    assert indexes["ix_notification_deliveries_status_created_at"] == ["status", "created_at"]


@pytest.mark.parametrize("status", ["planned", "accepted", "failed", "invalidated"])
def test_every_checkin_status_is_accepted(connection, status):
    add(connection, "checkin_instances", status=status)


@pytest.mark.parametrize("change", [{"status": "sent"}, {"reply_choice": "maybe"}])
def test_database_rejects_an_unknown_checkin_status_or_reply(connection, change):
    with pytest.raises(IntegrityError):
        add(connection, "checkin_instances", **change)


@pytest.mark.parametrize("choice", ["ok", "contact_me", None])
def test_a_checkin_reply_is_one_of_the_two_buttons_or_absent(connection, choice):
    add(connection, "checkin_instances", reply_choice=choice)


def test_a_member_has_one_checkin_per_local_day(connection):
    add(connection, "checkin_instances")
    add(connection, "checkin_instances", checkin_id="G" * 26, local_date=date(2026, 11, 29))
    add(connection, "checkin_instances", checkin_id="H" * 26, member_ref=OTHER)
    with pytest.raises(IntegrityError):
        add(connection, "checkin_instances", checkin_id="I" * 26)


def test_a_checkin_needs_an_existing_member(connection):
    with pytest.raises(IntegrityError):
        add(connection, "checkin_instances", member_ref="mem_unknown0")


def test_the_checkin_incident_round_trips_as_json(connection):
    add(connection, "checkin_instances", incident={"kind": "no_reply", "after_attempts": 3})
    row = connection.execute(select(Base.metadata.tables["checkin_instances"])).mappings().one()
    assert row["incident"] == {"kind": "no_reply", "after_attempts": 3}


def test_new_deliveries_and_checkins_start_pending_and_planned_without_attempts(delivery):
    with Session(delivery) as session:
        queued = NotificationDelivery(
            delivery_id="J" * 26,
            dedupe_key="other-key",
            member_ref=REF,
            contact_id="A" * 26,
            channel="telegram",
            kind="checkin_missed",
        )
        checkin = CheckinInstance(
            checkin_id="K" * 26,
            member_ref=REF,
            local_date=date(2026, 12, 1),
            checkin_time_local=time(18),
        )
        session.add_all([queued, checkin])
        session.flush()
        assert (queued.status, queued.attempts) == ("pending", 0)
        assert queued.created_at is not None
        assert (checkin.status, checkin.attempts) == ("planned", 0)
