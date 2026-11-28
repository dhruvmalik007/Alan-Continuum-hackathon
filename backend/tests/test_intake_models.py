"""The intake schema persists administrative facts, never clinical state."""

from datetime import UTC, datetime, time

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError

from app.models import Base

FIELDS = {
    "member_preferences": (
        "member_ref language time_zone checkin_time_local update_time_local "
        "paused notification_permission microphone_permission "
        "accessibility_aids home_list_status created_at updated_at"
    ),
    "intake_cases": (
        "intake_id member_ref independence_status entered_by_role "
        "submitted_at evidence_ref version superseded_at created_at "
        "updated_at"
    ),
    "consents": (
        "consent_id member_ref kind status granted_at withdrawn_at version "
        "evidence_ref created_at updated_at"
    ),
    "screening_decisions": (
        "decision_id member_ref intake_id decision reason evidence_refs "
        "policy_version decided_at superseded_at created_at updated_at"
    ),
    "voice_handoffs": (
        "handoff_id member_ref schema_version payload medication_plan_ref "
        "contact_plan_ref superseded_at created_at updated_at"
    ),
}


def test_intake_schema_has_only_the_reviewed_administrative_fields():
    for name, fields in FIELDS.items():
        assert name in Base.metadata.tables
        assert set(Base.metadata.tables[name].columns.keys()) == set(
            (fields + " synthetic").split()
        )
    birth_date = Base.metadata.tables["members"].c.birth_date
    assert birth_date.nullable
    assert str(birth_date.type) == "DATE"


NOW = datetime(2026, 11, 28, tzinfo=UTC)
REF = "mem_00000001"


def values(name):
    common = {"member_ref": REF}
    return (
        common
        | {
            "member_preferences": {},
            "intake_cases": {
                "intake_id": "0" * 26,
                "independence_status": "independent",
                "entered_by_role": "patient",
                "submitted_at": NOW,
                "evidence_ref": "record:intake",
                "version": 1,
            },
            "consents": {
                "consent_id": "1" * 26,
                "kind": "participation",
                "status": "current",
                "granted_at": NOW,
                "version": 1,
                "evidence_ref": "record:consent",
            },
            "screening_decisions": {
                "decision_id": "2" * 26,
                "intake_id": "0" * 26,
                "decision": "PASS",
                "reason": "eligible",
                "evidence_refs": [],
                "policy_version": "1.2.0",
                "decided_at": NOW,
            },
            "voice_handoffs": {
                "handoff_id": "3" * 26,
                "schema_version": "voice-handoff/1.0",
                "payload": {},
            },
        }[name]
    )


@pytest.fixture
def connection(db_engine):
    with db_engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
        conn.execute(
            insert(Base.metadata.tables["members"]),
            {"member_ref": REF, "created_at": NOW, "updated_at": NOW},
        )
        conn.execute(
            insert(Base.metadata.tables["intake_cases"]),
            values("intake_cases") | {"superseded_at": NOW},
        )
        yield conn
        conn.rollback()


@pytest.mark.parametrize("status", ["independent", "not_independent", None])
def test_independence_accepts_both_explicit_choices_and_unanswered(connection, status):
    connection.execute(
        insert(Base.metadata.tables["intake_cases"]),
        values("intake_cases")
        | {"intake_id": "4" * 26, "version": 2, "independence_status": status},
    )


@pytest.mark.parametrize(
    "table,change",
    [
        ("intake_cases", {"independence_status": "inferred"}),
        ("intake_cases", {"entered_by_role": "model"}),
        ("intake_cases", {"version": 0}),
        ("consents", {"kind": "other"}),
        ("consents", {"status": "inferred"}),
        ("consents", {"version": 0}),
        ("screening_decisions", {"decision": "MAYBE"}),
        ("member_preferences", {"home_list_status": "inferred"}),
        ("member_preferences", {"checkin_time_local": time(20), "update_time_local": time(20)}),
    ],
)
def test_database_rejects_invalid_administrative_values(connection, table, change):
    data = values(table) | change
    if table == "intake_cases":
        data["intake_id"] = "4" * 26
    with pytest.raises(IntegrityError):
        connection.execute(insert(Base.metadata.tables[table]), data)


@pytest.mark.parametrize(
    "name,key",
    [
        ("intake_cases", "intake_id"),
        ("consents", "consent_id"),
        ("screening_decisions", "decision_id"),
        ("voice_handoffs", "handoff_id"),
    ],
)
def test_only_one_current_record_is_allowed(connection, name, key):
    table = Base.metadata.tables[name]
    connection.execute(insert(table), values(name) | {key: "5" * 26})
    with pytest.raises(IntegrityError):
        connection.execute(insert(table), values(name) | {key: "6" * 26})


@pytest.mark.parametrize(
    "name,key",
    [
        ("intake_cases", "intake_id"),
        ("screening_decisions", "decision_id"),
        ("voice_handoffs", "handoff_id"),
    ],
)
def test_superseded_history_can_coexist_with_a_current_record(connection, name, key):
    table = Base.metadata.tables[name]
    connection.execute(insert(table), values(name) | {key: "5" * 26, "superseded_at": NOW})
    connection.execute(insert(table), values(name) | {key: "6" * 26})


def test_consent_current_uniqueness_is_per_kind_and_keeps_withdrawals(connection):
    table = Base.metadata.tables["consents"]
    connection.execute(insert(table), values("consents"))
    connection.execute(
        insert(table),
        values("consents") | {"consent_id": "5" * 26, "kind": "notification_permission"},
    )
    connection.execute(
        insert(table),
        values("consents") | {"consent_id": "6" * 26, "status": "withdrawn", "withdrawn_at": NOW},
    )
