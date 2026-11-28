"""Opt-in real PostgreSQL checks, in a temporary schema, never the public schema.

Run: TEST_POSTGRES_URL=postgresql+psycopg://... pytest -q tests/postgres_intake_check.py
The URL must target a disposable local Postgres. No .env is loaded.
"""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert
from test_db_voice_turn import (
    db_voice,
    test_cancellation_revokes_an_existing_demo_token_and_cached_reply,
    test_chat_loads_only_this_members_current_verified_synthetic_orders,
    test_chat_reads_current_contacts_instead_of_demo_relationships,
    test_configured_chat_does_not_construct_the_demo_world,
    test_configured_chat_uses_the_database_medication_state,
    test_database_failure_returns_503_rolls_back_and_never_falls_back_to_fixture,
    test_failed_database_commit_does_not_cache_a_successful_reply,
    test_missing_or_paused_handoff_is_unavailable,
)
from test_enrollment_profile import (
    test_cancel_invalidates_only_pending_work_for_this_member,
    test_edit_supersedes_intake_and_decision_and_versions_consent,
    test_exact_age_limits,
    test_failed_transaction_keeps_the_previous_profile_and_enrollment,
    test_profile_persists_and_evaluates_enrollment,
    test_removing_a_contact_keeps_delivery_history_and_cancels_pending_work,
    test_replayed_profile_does_not_create_another_intake,
    test_structured_medications_require_synthetic_guard_and_persist_orders,
    test_two_contacts_are_replaced_by_natural_key,
    test_unknown_and_straddling_age_cancel,
)
from test_handoff import (
    handoff_api,
    test_cancelled_member_cannot_read_an_existing_handoff,
    test_internal_handoff_returns_only_the_strict_contract,
    test_not_voice_ready_or_invalid_stored_handoff_is_404,
    test_profile_edit_supersedes_stale_handoff_even_when_still_pass,
)
from test_intake_models import (
    NOW,
    REF,
    test_consent_current_uniqueness_is_per_kind_and_keeps_withdrawals,
    test_database_rejects_invalid_administrative_values,
    test_independence_accepts_both_explicit_choices_and_unanswered,
    test_only_one_current_record_is_allowed,
    test_superseded_history_can_coexist_with_a_current_record,
    values,
)
from test_pairing import (
    test_a_code_can_be_consumed_only_once_across_sessions,
    test_database_allows_only_one_outstanding_invitation_per_member_role,
    test_expired_and_unknown_codes_cannot_be_consumed,
    test_expired_invitation_is_replaced_without_reviving_the_old_code,
    test_pair_replays_the_pending_invitation_without_duplicates,
)
from test_seed_demo import (
    test_every_seeded_row_is_explicitly_synthetic,
    test_seed_creates_ten_members_with_seven_pass_three_cancel_and_no_duplicates,
    test_seed_failure_rolls_back_the_entire_cohort,
    test_seed_refuses_a_non_synthetic_collision_without_changing_any_rows,
    test_seeded_handoffs_are_available_only_for_the_seven_pass_members,
)
from test_voice_events import (
    test_accepted_speech_persists_only_route_and_actions_and_replays_once,
    test_authorized_actions_queue_a_reference_only_delivery_once,
    test_cancelled_participant_is_rejected_even_for_a_replay,
    test_rejected_speech_has_a_distinct_code_and_no_database_effect,
    voice_api,
)
from test_voice_models import (
    test_database_rejects_invalid_voice_metadata_and_real_clinical_reports,
    test_voice_schema_contains_metadata_and_never_transcripts,
    voice_connection,
)

from app.models import Base
from scripts.run_migrations import run_migrations

# Imported tests exercise the actual migrated schema with the same assertions as SQLite.
__all__ = [
    "test_failed_database_commit_does_not_cache_a_successful_reply",
    "db_voice",
    "test_configured_chat_uses_the_database_medication_state",
    "test_chat_reads_current_contacts_instead_of_demo_relationships",
    "test_chat_loads_only_this_members_current_verified_synthetic_orders",
    "test_database_failure_returns_503_rolls_back_and_never_falls_back_to_fixture",
    "test_configured_chat_does_not_construct_the_demo_world",
    "test_cancellation_revokes_an_existing_demo_token_and_cached_reply",
    "test_missing_or_paused_handoff_is_unavailable",
    "voice_api",
    "test_rejected_speech_has_a_distinct_code_and_no_database_effect",
    "test_accepted_speech_persists_only_route_and_actions_and_replays_once",
    "test_cancelled_participant_is_rejected_even_for_a_replay",
    "test_authorized_actions_queue_a_reference_only_delivery_once",
    "voice_connection",
    "test_voice_schema_contains_metadata_and_never_transcripts",
    "test_database_rejects_invalid_voice_metadata_and_real_clinical_reports",
    "test_removing_a_contact_keeps_delivery_history_and_cancels_pending_work",
    "test_seed_creates_ten_members_with_seven_pass_three_cancel_and_no_duplicates",
    "test_every_seeded_row_is_explicitly_synthetic",
    "test_seed_refuses_a_non_synthetic_collision_without_changing_any_rows",
    "test_seeded_handoffs_are_available_only_for_the_seven_pass_members",
    "test_seed_failure_rolls_back_the_entire_cohort",
    "handoff_api",
    "test_internal_handoff_returns_only_the_strict_contract",
    "test_cancelled_member_cannot_read_an_existing_handoff",
    "test_not_voice_ready_or_invalid_stored_handoff_is_404",
    "test_profile_edit_supersedes_stale_handoff_even_when_still_pass",
    "test_profile_persists_and_evaluates_enrollment",
    "test_edit_supersedes_intake_and_decision_and_versions_consent",
    "test_exact_age_limits",
    "test_unknown_and_straddling_age_cancel",
    "test_replayed_profile_does_not_create_another_intake",
    "test_cancel_invalidates_only_pending_work_for_this_member",
    "test_two_contacts_are_replaced_by_natural_key",
    "test_structured_medications_require_synthetic_guard_and_persist_orders",
    "test_failed_transaction_keeps_the_previous_profile_and_enrollment",
    "test_a_code_can_be_consumed_only_once_across_sessions",
    "test_database_allows_only_one_outstanding_invitation_per_member_role",
    "test_expired_and_unknown_codes_cannot_be_consumed",
    "test_expired_invitation_is_replaced_without_reviving_the_old_code",
    "test_pair_replays_the_pending_invitation_without_duplicates",
    "test_consent_current_uniqueness_is_per_kind_and_keeps_withdrawals",
    "test_database_rejects_invalid_administrative_values",
    "test_independence_accepts_both_explicit_choices_and_unanswered",
    "test_only_one_current_record_is_allowed",
    "test_superseded_history_can_coexist_with_a_current_record",
]


@pytest.fixture
def db_engine():
    url = os.environ["TEST_POSTGRES_URL"]
    schema = "intake_test_" + uuid4().hex
    admin = create_engine(url, hide_parameters=True)
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    try:
        assert run_migrations(engine) == [
            "0000_schema_migrations.sql",
            "0001_members_profiles_documents.sql",
            "0002_intake_consent_decisions.sql",
            "0003_telegram_invitations.sql",
            "0004_profile_enrollment_support.sql",
            "0005_synthetic_enrollment.sql",
            "0006_voice_state.sql",
        ]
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
