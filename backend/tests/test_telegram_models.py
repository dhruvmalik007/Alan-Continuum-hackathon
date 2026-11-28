"""Telegram contacts and chat bindings: administrative facts and opaque references only."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import DataError, IntegrityError

from app.models import Base

FIELDS = {
    "contacts": (
        "contact_id member_ref role full_name relationship phone_e164 uses_telegram "
        "sharing_authorized sharing_scope recipient_opt_in opted_in_at bot_started_at "
        "created_at updated_at synthetic"
    ),
    "telegram_chat_bindings": (
        "binding_id contact_id chat_id chat_ref chat_type verified verified_at revoked_at"
    ),
    "telegram_updates": "update_id received_at payload_hash status processed_at",
}

NOW = datetime(2026, 11, 28, tzinfo=UTC)
REF = "mem_00000001"
OTHER = "mem_00000002"


def test_telegram_schema_has_only_the_reviewed_administrative_fields():
    for name, fields in FIELDS.items():
        assert name in Base.metadata.tables
        assert set(Base.metadata.tables[name].columns.keys()) == set(fields.split())


def values(name):
    return {
        "contacts": {
            "contact_id": "A" * 26,
            "member_ref": REF,
            "role": "family_member",
            "full_name": "Camille Fictive",
            "relationship": "daughter",
            "phone_e164": "+33612345678",
            "uses_telegram": True,
            "sharing_authorized": True,
            "sharing_scope": ["checkin_status"],
            "recipient_opt_in": True,
            "created_at": NOW,
            "updated_at": NOW,
        },
        "telegram_chat_bindings": {
            "binding_id": "B" * 26,
            "contact_id": "A" * 26,
            "chat_id": 100200300,
            "chat_ref": "cref_one",
            "chat_type": "private",
            "verified": True,
            "verified_at": NOW,
        },
        "telegram_updates": {
            "update_id": 9001,
            "received_at": NOW,
            "payload_hash": "f" * 64,
            "status": "received",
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


def add(conn, name, **change):
    conn.execute(insert(Base.metadata.tables[name]), values(name) | change)


@pytest.fixture
def contact(connection):
    add(connection, "contacts")
    return connection


def test_a_valid_contact_binding_and_update_are_accepted(contact):
    add(contact, "telegram_chat_bindings")
    add(contact, "telegram_updates")


@pytest.mark.parametrize(
    "change",
    [
        {"role": "neighbour"},
        {"phone_e164": "0612345678"},
        {"phone_e164": "+0612345678"},
        {"phone_e164": "+33 6 12 34 56"},
        {"phone_e164": "+33612"},
    ],
)
def test_database_rejects_an_invalid_contact_role_or_phone(connection, change):
    with pytest.raises(IntegrityError):
        add(connection, "contacts", **change)


def test_database_rejects_a_phone_number_longer_than_e164_allows(connection):
    # The CHECK refuses 16 digits; PostgreSQL's VARCHAR(16) may refuse the 17 characters first.
    with pytest.raises((IntegrityError, DataError)):
        add(connection, "contacts", phone_e164="+3361234567890123")


def test_a_contact_may_have_no_phone_yet(connection):
    add(connection, "contacts", phone_e164=None)
    add(connection, "contacts", contact_id="C" * 26, member_ref=OTHER, phone_e164=None)


def test_a_member_has_one_contact_per_role_but_may_have_both_roles(contact):
    add(contact, "contacts", contact_id="C" * 26, role="caregiver", phone_e164="+33600000001")
    with pytest.raises(IntegrityError):
        add(contact, "contacts", contact_id="D" * 26, phone_e164="+33600000002")


def test_a_phone_number_may_be_shared_by_contacts_of_different_members(contact):
    # A caregiver following several patients keeps one phone; migration 0010 made the
    # column a lookup index, not a unique one. (member_ref, role) still is (see above).
    add(contact, "contacts", contact_id="C" * 26, member_ref=OTHER)


def test_a_contact_needs_an_existing_member(connection):
    with pytest.raises(IntegrityError):
        add(connection, "contacts", member_ref="mem_unknown0")


@pytest.mark.parametrize("kind", ["group", "supergroup", "channel"])
def test_only_private_chats_can_be_bound(contact, kind):
    with pytest.raises(IntegrityError):
        add(contact, "telegram_chat_bindings", chat_type=kind)


@pytest.fixture
def bound_contact(contact):
    add(contact, "telegram_chat_bindings")
    add(contact, "contacts", contact_id="C" * 26, member_ref=OTHER, phone_e164="+33600000003")
    return contact


def test_a_contact_has_at_most_one_binding(bound_contact):
    with pytest.raises(IntegrityError):
        add(
            bound_contact,
            "telegram_chat_bindings",
            binding_id="C" * 26,
            chat_id=555,
            chat_ref="cref_two",
        )


def test_a_chat_id_is_bound_to_one_contact_only(bound_contact):
    with pytest.raises(IntegrityError):
        add(
            bound_contact,
            "telegram_chat_bindings",
            binding_id="C" * 26,
            contact_id="C" * 26,
            chat_ref="cref_two",
        )


def test_a_chat_ref_is_unique(bound_contact):
    with pytest.raises(IntegrityError):
        add(
            bound_contact,
            "telegram_chat_bindings",
            binding_id="C" * 26,
            contact_id="C" * 26,
            chat_id=555,
        )


def test_a_binding_needs_an_existing_contact(connection):
    with pytest.raises(IntegrityError):
        add(connection, "telegram_chat_bindings")


def test_a_replayed_update_id_is_refused(connection):
    add(connection, "telegram_updates")
    with pytest.raises(IntegrityError):
        add(connection, "telegram_updates", payload_hash="e" * 64)
