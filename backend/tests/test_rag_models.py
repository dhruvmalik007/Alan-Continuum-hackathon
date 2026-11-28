"""RAG persistence stores references, offsets and descriptive facts of invented notes only."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app.models import Base

NOW = datetime(2026, 11, 28, tzinfo=UTC)
REF = "mem_00000001"

FIELDS = {
    "policy_documents": (
        "policy_doc_id policy_id version effective_date status checksum created_at updated_at"
    ),
    "policy_passages": (
        "passage_ref policy_doc_id passage_key position title text created_at updated_at"
    ),
    "intake_notes": (
        "note_id member_ref doc_ref note_date author_role synthetic text checksum "
        "created_at updated_at"
    ),
    "note_passages": "passage_ref note_id position start_offset text created_at updated_at",
    "rag_runs": (
        "run_id member_ref mode review_mode model policy_doc_id passage_count fact_count "
        "rejected_count error_type created_at"
    ),
    "extracted_facts": (
        "fact_id run_id field value assertion clinical_status resolution created_at"
    ),
    "fact_evidence": "evidence_id fact_id passage_ref span_start span_end created_at",
    "model_calls": (
        "call_id run_id purpose provider model status error_type passage_count created_at"
    ),
}


def test_rag_schema_has_only_the_reviewed_fields():
    for name, fields in FIELDS.items():
        assert name in Base.metadata.tables, name
        assert set(Base.metadata.tables[name].columns.keys()) == set(fields.split()), name


def test_model_calls_never_hold_a_prompt_or_a_raw_reply():
    forbidden = {"prompt", "system", "messages", "request", "response", "reply", "raw", "body"}
    for column in Base.metadata.tables["model_calls"].columns.keys():
        assert not (set(column.split("_")) & forbidden), column


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(
            insert(Base.metadata.tables["members"]).values(
                member_ref=REF, display_name="Demo", created_at=NOW, updated_at=NOW
            )
        )
    return db_engine


def note(**over):
    return {
        "note_id": "0" * 26,
        "member_ref": REF,
        "doc_ref": "note:DEMO-001:intake-2026-11-18",
        "note_date": date(2026, 11, 18),
        "author_role": "intake coordinator (fictional)",
        "synthetic": True,
        "text": "She wears glasses.",
        "checksum": "a" * 64,
        "created_at": NOW,
        "updated_at": NOW,
    } | over


def test_a_note_must_be_flagged_synthetic(seeded):
    table = Base.metadata.tables["intake_notes"]
    with seeded.begin() as conn:
        conn.execute(insert(table).values(note()))
    with pytest.raises(IntegrityError), seeded.begin() as conn:
        conn.execute(insert(table).values(note(note_id="1" * 26, doc_ref="other", synthetic=False)))


def run(**over):
    return {
        "run_id": "2" * 26,
        "member_ref": REF,
        "mode": "offline_fixture",
        "review_mode": "none",
        "model": None,
        "policy_doc_id": None,
        "passage_count": 1,
        "fact_count": 0,
        "rejected_count": 0,
        "error_type": None,
        "created_at": NOW,
    } | over


def fact(**over):
    return {
        "fact_id": "3" * 26,
        "run_id": "2" * 26,
        "field": "condition",
        "value": "type 2 diabetes",
        "assertion": "affirmed",
        "clinical_status": "active",
        "resolution": "stated",
        "created_at": NOW,
    } | over


def rejected(engine, table, values):
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(insert(Base.metadata.tables[table]).values(values))


def test_a_run_records_only_a_known_mode(seeded):
    with seeded.begin() as conn:
        conn.execute(insert(Base.metadata.tables["rag_runs"]).values(run()))
    for mode in ("live", "fixture", ""):
        rejected(seeded, "rag_runs", run(run_id="4" * 26, mode=mode))
    rejected(seeded, "rag_runs", run(run_id="4" * 26, review_mode="hosted_live"))


@pytest.mark.parametrize("field", ["independence_status", "consent", "age", "decision"])
def test_a_fact_has_no_slot_for_declaration_consent_age_or_decision(seeded, field):
    with seeded.begin() as conn:
        conn.execute(insert(Base.metadata.tables["rag_runs"]).values(run()))
        conn.execute(insert(Base.metadata.tables["extracted_facts"]).values(fact()))
    rejected(seeded, "extracted_facts", fact(fact_id="5" * 26, field=field))


def test_evidence_needs_a_non_empty_span(seeded):
    with seeded.begin() as conn:
        conn.execute(insert(Base.metadata.tables["intake_notes"]).values(note()))
        conn.execute(
            insert(Base.metadata.tables["note_passages"]).values(
                passage_ref="note:DEMO-001:intake-2026-11-18#p1",
                note_id="0" * 26,
                position=1,
                start_offset=0,
                text="She wears glasses.",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        conn.execute(insert(Base.metadata.tables["rag_runs"]).values(run()))
        conn.execute(insert(Base.metadata.tables["extracted_facts"]).values(fact()))
    evidence = {
        "evidence_id": "6" * 26,
        "fact_id": "3" * 26,
        "passage_ref": "note:DEMO-001:intake-2026-11-18#p1",
        "span_start": 4,
        "span_end": 4,
        "created_at": NOW,
    }
    rejected(seeded, "fact_evidence", evidence)
    with seeded.begin() as conn:
        conn.execute(
            insert(Base.metadata.tables["fact_evidence"]).values(evidence | {"span_end": 9})
        )
