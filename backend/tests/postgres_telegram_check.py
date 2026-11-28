"""Opt-in real PostgreSQL checks for the Telegram tables and the notification ledger.

Run: TEST_POSTGRES_URL=postgresql+psycopg://... pytest -q tests/postgres_telegram_check.py
Same rules as postgres_intake_check.py: a disposable local Postgres, a temporary schema,
no .env. The SQLite tests prove the logic; this proves the reviewed migrations enforce it.
"""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.exc import IntegrityError
from test_notification_ledger_models import (
    contact_connection,
    delivery,
    test_a_checkin_needs_an_existing_member,
    test_a_checkin_reply_is_one_of_the_two_buttons_or_absent,
    test_a_dedupe_key_is_used_by_one_delivery_only,
    test_a_delivery_needs_an_existing_member_and_contact,
    test_a_member_has_one_checkin_per_local_day,
    test_an_attempt_needs_an_existing_delivery,
    test_attempt_numbers_are_unique_per_delivery,
    test_database_rejects_an_unknown_checkin_status_or_reply,
    test_database_rejects_an_unknown_delivery_status,
    test_every_checkin_status_is_accepted,
    test_every_delivery_status_of_the_state_machine_is_accepted,
    test_new_deliveries_and_checkins_start_pending_and_planned_without_attempts,
    test_the_checkin_incident_round_trips_as_json,
    test_valid_ledger_rows_are_accepted,
)
from test_telegram_bindings import (
    session,
    test_a_chat_cannot_be_bound_to_two_contacts,
    test_a_group_chat_cannot_be_bound_and_leaves_no_row,
    test_only_the_dispatcher_lookup_returns_the_chat_id,
    test_the_binding_for_a_contact_carries_only_the_chat_ref,
    test_the_dispatcher_lookup_ignores_an_unverified_binding,
    test_the_dispatcher_lookup_ignores_unknown_and_revoked_bindings,
)
from test_telegram_models import (
    NOW,
    OTHER,
    REF,
    add,
    bound_contact,
    contact,
    test_a_binding_needs_an_existing_contact,
    test_a_chat_id_is_bound_to_one_contact_only,
    test_a_chat_ref_is_unique,
    test_a_contact_has_at_most_one_binding,
    test_a_contact_may_have_no_phone_yet,
    test_a_contact_needs_an_existing_member,
    test_a_member_has_one_contact_per_role_but_may_have_both_roles,
    test_a_phone_number_belongs_to_one_contact,
    test_a_replayed_update_id_is_refused,
    test_a_valid_contact_binding_and_update_are_accepted,
    test_database_rejects_a_phone_number_longer_than_e164_allows,
    test_database_rejects_an_invalid_contact_role_or_phone,
    test_only_private_chats_can_be_bound,
)
from test_telegram_webhook import (
    hook,
    test_a_database_conflict_while_binding_rolls_back_the_invitation_too,
    test_a_relative_who_stopped_can_link_again_with_a_new_code,
    test_a_used_code_links_nothing_the_second_time,
    test_an_unknown_or_expired_code_gets_a_polite_reply_and_no_link,
    test_an_update_that_failed_midway_is_not_ignored_when_telegram_resends_it,
    test_every_branch_sends_exactly_one_reply,
    test_start_creates_a_contact_with_the_fixed_name_and_no_phone_or_relationship,
    test_start_from_a_group_is_refused_and_links_nothing,
    test_start_with_a_valid_code_links_the_chat_and_replies,
    test_stop_is_idempotent,
    test_stop_revokes_the_binding_and_the_opt_in,
    test_the_same_update_id_is_processed_once,
)

from app.models import Base
from scripts.run_migrations import MIGRATIONS_DIR, run_migrations

# Imported tests and fixtures run against the migrated schema with the SQLite assertions.
__all__ = [
    "hook",
    "test_a_database_conflict_while_binding_rolls_back_the_invitation_too",
    "test_a_relative_who_stopped_can_link_again_with_a_new_code",
    "test_a_used_code_links_nothing_the_second_time",
    "test_an_unknown_or_expired_code_gets_a_polite_reply_and_no_link",
    "test_an_update_that_failed_midway_is_not_ignored_when_telegram_resends_it",
    "test_every_branch_sends_exactly_one_reply",
    "test_start_creates_a_contact_with_the_fixed_name_and_no_phone_or_relationship",
    "test_start_from_a_group_is_refused_and_links_nothing",
    "test_start_with_a_valid_code_links_the_chat_and_replies",
    "test_stop_is_idempotent",
    "test_stop_revokes_the_binding_and_the_opt_in",
    "test_the_same_update_id_is_processed_once",
    "bound_contact",
    "contact",
    "contact_connection",
    "delivery",
    "session",
    "test_a_binding_needs_an_existing_contact",
    "test_a_chat_cannot_be_bound_to_two_contacts",
    "test_a_chat_id_is_bound_to_one_contact_only",
    "test_a_chat_ref_is_unique",
    "test_a_checkin_needs_an_existing_member",
    "test_a_checkin_reply_is_one_of_the_two_buttons_or_absent",
    "test_a_contact_has_at_most_one_binding",
    "test_a_contact_may_have_no_phone_yet",
    "test_a_contact_needs_an_existing_member",
    "test_a_dedupe_key_is_used_by_one_delivery_only",
    "test_a_delivery_needs_an_existing_member_and_contact",
    "test_a_group_chat_cannot_be_bound_and_leaves_no_row",
    "test_a_member_has_one_checkin_per_local_day",
    "test_a_member_has_one_contact_per_role_but_may_have_both_roles",
    "test_a_phone_number_belongs_to_one_contact",
    "test_a_replayed_update_id_is_refused",
    "test_a_valid_contact_binding_and_update_are_accepted",
    "test_an_attempt_needs_an_existing_delivery",
    "test_attempt_numbers_are_unique_per_delivery",
    "test_database_rejects_a_phone_number_longer_than_e164_allows",
    "test_database_rejects_an_invalid_contact_role_or_phone",
    "test_database_rejects_an_unknown_checkin_status_or_reply",
    "test_database_rejects_an_unknown_delivery_status",
    "test_every_checkin_status_is_accepted",
    "test_every_delivery_status_of_the_state_machine_is_accepted",
    "test_new_deliveries_and_checkins_start_pending_and_planned_without_attempts",
    "test_only_private_chats_can_be_bound",
    "test_only_the_dispatcher_lookup_returns_the_chat_id",
    "test_the_binding_for_a_contact_carries_only_the_chat_ref",
    "test_the_checkin_incident_round_trips_as_json",
    "test_the_dispatcher_lookup_ignores_an_unverified_binding",
    "test_the_dispatcher_lookup_ignores_unknown_and_revoked_bindings",
    "test_valid_ledger_rows_are_accepted",
]


@pytest.fixture
def db_engine():
    url = os.environ["TEST_POSTGRES_URL"]
    schema = "telegram_test_" + uuid4().hex
    admin = create_engine(url, hide_parameters=True)
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    try:
        every_file = sorted(path.name for path in MIGRATIONS_DIR.glob("*.sql"))
        assert {
            "0004_profile_enrollment_support.sql",
            "0008_telegram_bindings_and_ledger.sql",
            "0009_contacts_telegram_alignment.sql",
        } <= set(every_file)
        assert run_migrations(engine) == every_file
        assert run_migrations(engine) == []
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


@pytest.fixture
def connection(db_engine):
    with db_engine.connect() as conn:
        for ref in (REF, OTHER):
            conn.execute(
                insert(Base.metadata.tables["members"]),
                {"member_ref": ref, "created_at": NOW, "updated_at": NOW},
            )
        yield conn
        conn.rollback()


def test_postgres_rejects_a_phone_number_followed_by_a_newline(connection):
    # Python's `$` accepts a trailing newline, PostgreSQL's does not: only this run can tell.
    with pytest.raises(IntegrityError):
        add(connection, "contacts", phone_e164="+33612345678\n")
