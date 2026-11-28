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
    test_profile_edit_replaces_handoff_when_still_pass,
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
from test_rag_models import (
    seeded,
    test_a_fact_has_no_slot_for_declaration_consent_age_or_decision,
    test_a_note_must_be_flagged_synthetic,
    test_a_run_records_only_a_known_mode,
    test_evidence_needs_a_non_empty_span,
)
from test_rag_service import (
    session,
    test_a_fixture_run_stores_the_facts_with_exact_spans,
    test_a_hosted_run_records_its_mode_and_one_call_with_no_content,
    test_a_member_without_notes_makes_no_model_call,
    test_a_value_longer_than_the_column_is_rejected_instead_of_stored_or_cut,
    test_database_search_returns_the_same_hits_as_the_in_memory_index,
    test_evidence_quoting_another_members_passage_is_rejected_and_stores_nothing,
    test_extracted_facts_never_change_declaration_consent_age_or_decision,
    test_extraction_reads_the_stored_passages_not_a_copy,
    test_search_over_the_database_never_surfaces_another_members_note,
)
from test_seed_demo import (
    test_every_seeded_row_is_explicitly_synthetic,
    test_seed_creates_ten_members_with_seven_pass_three_cancel_and_no_duplicates,
    test_seed_failure_rolls_back_the_entire_cohort,
    test_seed_refuses_a_non_synthetic_collision_without_changing_any_rows,
    test_seeded_handoffs_are_available_only_for_the_seven_pass_members,
)
from test_seed_rag import (
    members,
    test_a_changed_note_with_the_same_reference_is_refused_not_overwritten,
    test_a_changed_policy_with_the_same_version_is_refused_not_overwritten,
    test_a_failure_part_way_rolls_back_the_whole_seed,
    test_seed_loads_the_policy_and_ten_notes_and_rerunning_adds_nothing,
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
    "seeded",
    "test_a_fact_has_no_slot_for_declaration_consent_age_or_decision",
    "test_a_note_must_be_flagged_synthetic",
    "test_a_run_records_only_a_known_mode",
    "test_evidence_needs_a_non_empty_span",
    "session",
    "test_a_fixture_run_stores_the_facts_with_exact_spans",
    "test_a_hosted_run_records_its_mode_and_one_call_with_no_content",
    "test_a_member_without_notes_makes_no_model_call",
    "test_a_value_longer_than_the_column_is_rejected_instead_of_stored_or_cut",
    "test_database_search_returns_the_same_hits_as_the_in_memory_index",
    "test_evidence_quoting_another_members_passage_is_rejected_and_stores_nothing",
    "test_extracted_facts_never_change_declaration_consent_age_or_decision",
    "test_extraction_reads_the_stored_passages_not_a_copy",
    "test_search_over_the_database_never_surfaces_another_members_note",
    "members",
    "test_a_changed_note_with_the_same_reference_is_refused_not_overwritten",
    "test_a_changed_policy_with_the_same_version_is_refused_not_overwritten",
    "test_a_failure_part_way_rolls_back_the_whole_seed",
    "test_seed_loads_the_policy_and_ten_notes_and_rerunning_adds_nothing",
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
    "test_profile_edit_replaces_handoff_when_still_pass",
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
            "0007_rag_state.sql",
            "0008_telegram_bindings_and_ledger.sql",
            "0009_contacts_telegram_alignment.sql",
            "0010_shared_caregiver_contacts.sql",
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
