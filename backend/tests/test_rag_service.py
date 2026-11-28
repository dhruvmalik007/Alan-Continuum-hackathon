"""In production the passages come from the database, scoped to one member, never across members."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import (
    ExtractedFact,
    FactEvidence,
    IntakeNote,
    ModelCall,
    NotePassage,
    PolicyDocument,
    RagRun,
)
from app.models.base import Base
from app.services import rag as rag_service
from app.services.voice_turn import participant_ref
from scripts.seed_demo import seed_demo
from scripts.seed_rag import seed_rag

A, B = "DEMO-001", "DEMO-004"


@pytest.fixture
def session(db_engine):
    with Session(db_engine, expire_on_commit=False) as s:
        seed_demo(s)
        seed_rag(s)
        yield s


def store_index(session):
    from screening.rag import StoreIndex

    return StoreIndex(rag_service.SqlPassageStore(session))


class Recorder:
    """An adapter that only remembers what it was given."""

    mode, model, label = "none", None, "recorder"

    def __init__(self, facts=None):
        self.seen, self.facts = [], facts or []

    def extract(self, passages):
        self.seen.extend(passages)
        return self.facts


class FakeClient:
    """Stands in for the SDK client: answers with the given quotes, aliased like the real call."""

    def __init__(self, quotes=(), stop_reason="end_turn"):
        self.quotes, self.stop_reason, self.requests = quotes, stop_reason, []
        self.messages = self

    def create(self, **request):
        self.requests.append(request)
        passages = json.loads(request["messages"][0]["content"])["passages"]
        facts = []
        for field, value, quote in self.quotes:
            home = next(p for p in passages if quote in p["text"])
            facts.append(
                {
                    "field": field,
                    "value": value,
                    "assertion": "affirmed",
                    "clinical_status": "active",
                    "evidence": [{"passage_id": home["passage_id"], "quote": quote}],
                }
            )
        body = json.dumps({"facts": facts})
        return SimpleNamespace(
            stop_reason=self.stop_reason, content=[SimpleNamespace(type="text", text=body)]
        )


def test_search_over_the_database_never_surfaces_another_members_note(session):
    mine, theirs = participant_ref(A), participant_ref(B)
    index = store_index(session)
    assert index.search("colorectal cancer chemotherapy", theirs, include_policy=False)
    for _, passage in index.search("colorectal cancer chemotherapy", mine, k=50):
        assert passage.scope in (mine, "policy")
        assert "chemotherapy" not in passage.text
    assert index.scoped("mem_unknown00") == []


def test_database_search_returns_the_same_hits_as_the_in_memory_index(session):
    from screening import rag
    from screening.demo import build_demo

    memory = rag.build_index(build_demo())
    index = store_index(session)
    for number in range(1, 11):
        participant = f"DEMO-{number:03d}"
        query = "diabetes tablets glasses walking nurse allergic"
        expected = [(s, p.passage_id) for s, p in memory.search(query, participant, k=8)]
        stored = [
            (s, p.passage_id) for s, p in index.search(query, participant_ref(participant), k=8)
        ]
        assert stored == expected, participant


def test_extraction_reads_the_stored_passages_not_a_copy(session):
    ref = participant_ref(A)
    marker = "Marker sentence that exists only in the database."
    first = session.scalar(
        select(NotePassage)
        .join(IntakeNote)
        .where(IntakeNote.member_ref == ref)
        .order_by(NotePassage.position)
    )
    session.execute(
        update(NotePassage).where(NotePassage.passage_ref == first.passage_ref).values(text=marker)
    )
    recorder = Recorder()
    rag_service.run_extraction(session, ref, recorder)
    assert marker in [p.text for p in recorder.seen]
    assert {p.scope for p in recorder.seen} == {ref}


def test_a_fixture_run_stores_the_facts_with_exact_spans(session):
    from screening.rag import OfflineFixtureAdapter

    ref = participant_ref(A)
    run = rag_service.run_extraction(session, ref, OfflineFixtureAdapter())
    assert (run.mode, run.review_mode, run.model, run.error_type) == (
        "offline_fixture",
        "none",
        None,
        None,
    )
    assert run.policy_doc_id == session.scalar(select(PolicyDocument.policy_doc_id))
    facts = session.scalars(select(ExtractedFact).where(ExtractedFact.run_id == run.run_id)).all()
    assert (run.fact_count, run.rejected_count) == (len(facts), 0) and len(facts) == 4
    assert ("allergy", "penicillin", "affirmed") in {(f.field, f.value, f.assertion) for f in facts}
    note = session.scalar(select(IntakeNote).where(IntakeNote.member_ref == ref))
    spans = session.scalars(
        select(FactEvidence).where(FactEvidence.fact_id.in_([f.fact_id for f in facts]))
    ).all()
    assert len(spans) == 4
    assert "allergic to penicillin" in {note.text[e.span_start : e.span_end] for e in spans}
    assert run.passage_count == len(
        session.scalars(select(NotePassage).where(NotePassage.note_id == note.note_id)).all()
    )
    assert session.scalar(select(ModelCall)) is None


def test_a_run_without_a_model_records_mode_none_and_no_facts(session):
    from screening.rag import NoModelAdapter

    run = rag_service.run_extraction(session, participant_ref(A), NoModelAdapter())
    assert (run.mode, run.fact_count, run.model) == ("none", 0, None)
    assert session.scalar(select(ExtractedFact)) is None


def test_a_hosted_run_records_its_mode_and_one_call_with_no_content(session):
    from screening.rag import HostedAdapter

    client = FakeClient([("allergy", "penicillin", "allergic to penicillin")])
    run = rag_service.run_extraction(
        session, participant_ref(A), HostedAdapter("claude-haiku-5-5", client=client)
    )
    assert (run.mode, run.model, run.fact_count) == ("hosted", "claude-haiku-5-5", 1)
    call = session.scalar(select(ModelCall))
    assert (call.run_id, call.purpose, call.provider, call.model, call.status) == (
        run.run_id,
        "extract",
        "anthropic",
        "claude-haiku-5-5",
        "ok",
    )
    assert call.passage_count == run.passage_count
    stored = json.dumps(
        [dict(row._mapping) for row in session.execute(select(*ModelCall.__table__.c))],
        default=str,
    )
    sent = client.requests[0]["messages"][0]["content"]
    for passage in json.loads(sent)["passages"]:
        assert passage["text"] not in stored


def test_a_failed_call_keeps_the_error_class_and_never_its_message(session):
    from screening.rag import HostedAdapter

    ref = participant_ref(A)
    refused = HostedAdapter("m", client=FakeClient(stop_reason="refusal"))
    run = rag_service.run_extraction(session, ref, refused)
    assert (run.mode, run.fact_count, run.error_type) == ("hosted", 0, "AdapterError")
    call = session.scalar(select(ModelCall))
    assert (call.status, call.error_type) == ("error", "AdapterError")
    assert "refusal" not in json.dumps([run.error_type, call.error_type])


def test_evidence_quoting_another_members_passage_is_rejected_and_stores_nothing(session):
    other = session.scalar(
        select(NotePassage).join(IntakeNote).where(IntakeNote.member_ref == participant_ref(B))
    )
    stolen = {
        "field": "condition",
        "value": "colorectal cancer",
        "assertion": "affirmed",
        "clinical_status": "active",
        "evidence": [{"passage_id": other.passage_ref, "quote": other.text[:10]}],
    }
    run = rag_service.run_extraction(session, participant_ref(A), Recorder([stolen]))
    assert (run.fact_count, run.rejected_count) == (0, 1)
    assert session.scalar(select(ExtractedFact)) is None
    assert session.scalar(select(FactEvidence)) is None


def snapshot(session):
    names = (
        "members",
        "member_preferences",
        "intake_cases",
        "consents",
        "screening_decisions",
        "voice_handoffs",
        "contacts",
    )
    return {
        name: sorted(map(tuple, session.execute(select(Base.metadata.tables[name])).all()), key=str)
        for name in names
    }


def test_extracted_facts_never_change_declaration_consent_age_or_decision(session):
    from screening.rag import OfflineFixtureAdapter

    before = snapshot(session)
    for number in range(1, 11):
        ref = participant_ref(f"DEMO-{number:03d}")
        rag_service.run_extraction(session, ref, OfflineFixtureAdapter())
    declaration = {
        "field": "independence_status",
        "value": "independent",
        "assertion": "affirmed",
        "clinical_status": "unknown",
        "evidence": [{"passage_id": "x", "quote": "y"}],
    }
    run = rag_service.run_extraction(session, participant_ref(A), Recorder([declaration]))
    assert (run.fact_count, run.rejected_count) == (0, 1)
    assert (
        session.scalar(select(ExtractedFact).where(ExtractedFact.field == "independence_status"))
        is None
    )
    assert session.scalar(select(RagRun.run_id)) is not None
    assert snapshot(session) == before


def test_an_unknown_member_is_not_found_and_records_no_run(session):
    from screening.rag import NoModelAdapter

    with pytest.raises(NotFoundError):
        rag_service.run_extraction(session, "mem_nobody000", NoModelAdapter())
    assert session.scalar(select(RagRun)) is None


def test_a_value_longer_than_the_column_is_rejected_instead_of_stored_or_cut(session):
    ref = participant_ref(A)
    first = session.scalar(select(NotePassage).join(IntakeNote).where(IntakeNote.member_ref == ref))
    long_fact = {
        "field": "condition",
        "value": "x" * 300,
        "assertion": "affirmed",
        "clinical_status": "active",
        "evidence": [{"passage_id": first.passage_ref, "quote": first.text[:5]}],
    }
    run = rag_service.run_extraction(session, ref, Recorder([long_fact]))
    assert (run.fact_count, run.rejected_count) == (0, 1)
    assert session.scalar(select(ExtractedFact)) is None


def test_a_member_without_notes_makes_no_model_call(session):
    from datetime import UTC, datetime

    from screening.rag import HostedAdapter

    from app.models.member import Member

    now = datetime.now(UTC)
    session.add(
        Member(member_ref="mem_nonotes00", display_name="Demo", created_at=now, updated_at=now)
    )
    session.commit()
    client = FakeClient()
    run = rag_service.run_extraction(
        session, "mem_nonotes00", HostedAdapter("claude-haiku-5-5", client=client)
    )
    assert (run.mode, run.passage_count, run.fact_count) == ("hosted", 0, 0)
    assert client.requests == []
    assert session.scalar(select(ModelCall)) is None
