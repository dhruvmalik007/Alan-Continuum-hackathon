"""The policy and the ten invented notes load once, checksummed, and never change silently."""

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.models import IntakeNote, NotePassage, PolicyDocument, PolicyPassage
from app.models.member import Member
from scripts.seed_demo import seed_demo
from scripts.seed_rag import seed_rag


def expected_counts() -> dict[str, int]:
    """What the in-memory index holds, which the database must reproduce."""
    from screening import rag
    from screening.demo import build_demo

    passages = rag.build_index(build_demo()).passages
    policy = [p for p in passages if p.scope == rag.POLICY_SCOPE]
    return {
        "policy_documents": 1,
        "policy_passages": len(policy),
        "intake_notes": 10,
        "note_passages": len(passages) - len(policy),
    }


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


@pytest.fixture
def members(db_engine):
    with Session(db_engine) as session:
        seed_demo(session)
    return db_engine


def test_seed_loads_the_policy_and_ten_notes_and_rerunning_adds_nothing(members):
    with Session(members) as session:
        first = seed_rag(session)
        ids = set(session.scalars(select(IntakeNote.note_id)))
        policy_id = session.scalar(select(PolicyDocument.policy_doc_id))
        second = seed_rag(session)
        assert first == second == expected_counts()
        assert count(session, PolicyDocument) == 1
        assert count(session, PolicyPassage) == expected_counts()["policy_passages"]
        assert count(session, IntakeNote) == 10
        assert count(session, NotePassage) == expected_counts()["note_passages"]
        assert set(session.scalars(select(IntakeNote.note_id))) == ids
        assert session.scalar(select(PolicyDocument.policy_doc_id)) == policy_id


def test_each_seeded_member_gets_exactly_one_synthetic_note(members):
    with Session(members) as session:
        seed_rag(session)
        notes = session.scalars(select(IntakeNote)).all()
        assert {n.member_ref for n in notes} == set(session.scalars(select(Member.member_ref)))
        assert len(notes) == len({n.member_ref for n in notes}) == 10
        assert all(n.synthetic is True for n in notes)
        assert all(len(n.checksum) == 64 for n in notes)


def test_stored_passages_match_the_in_memory_index(members):
    from screening import rag
    from screening.demo import build_demo

    with Session(members) as session:
        seed_rag(session)
        stored = {p.passage_ref: p for p in session.scalars(select(NotePassage))}
    memory = [p for p in rag.build_index(build_demo()).passages if p.scope != rag.POLICY_SCOPE]
    assert set(stored) == {p.passage_id for p in memory}
    for passage in memory:
        assert stored[passage.passage_id].text == passage.text
        assert stored[passage.passage_id].start_offset == passage.start


def test_a_changed_note_with_the_same_reference_is_refused_not_overwritten(members, monkeypatch):
    from screening import demo

    with Session(members) as session:
        seed_rag(session)
        before = session.scalars(select(IntakeNote.checksum).order_by(IntakeNote.doc_ref)).all()
    original = demo.build_demo

    def drifted():
        data = original()
        data["participants"][0]["intake_notes"][0]["text"] += " Added later."
        return data

    monkeypatch.setattr(demo, "build_demo", drifted)
    with Session(members) as session:
        with pytest.raises(ConflictError) as raised:
            seed_rag(session)
        assert raised.value.reason == "source_drift"
        assert (
            session.scalars(select(IntakeNote.checksum).order_by(IntakeNote.doc_ref)).all()
            == before
        )


def test_a_changed_policy_with_the_same_version_is_refused_not_overwritten(members, monkeypatch):
    from screening import rag

    with Session(members) as session:
        seed_rag(session)
        before = session.scalar(select(PolicyDocument.checksum))
    original = rag.load_policy

    def drifted(*args, **kwargs):
        policy = original(*args, **kwargs)
        policy["passages"][0]["text"] += " Edited without a new version."
        return policy

    monkeypatch.setattr(rag, "load_policy", drifted)
    with Session(members) as session:
        with pytest.raises(ConflictError) as raised:
            seed_rag(session)
        assert raised.value.reason == "source_drift"
        assert session.scalar(select(PolicyDocument.checksum)) == before


def test_seed_needs_the_enrollment_cohort_first_and_writes_nothing_otherwise(db_engine):
    with Session(db_engine) as session:
        with pytest.raises(ConflictError) as raised:
            seed_rag(session)
        assert raised.value.reason == "members_not_seeded"
        assert count(session, PolicyDocument) == 0
        assert count(session, IntakeNote) == 0


def test_a_failure_part_way_rolls_back_the_whole_seed(members):
    def fail(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO note_passages"):
            raise OperationalError("test-only", {}, RuntimeError("fake database failure"))

    event.listen(members, "before_cursor_execute", fail)
    try:
        with Session(members) as session, pytest.raises(OperationalError):
            seed_rag(session)
    finally:
        event.remove(members, "before_cursor_execute", fail)
    with Session(members) as session:
        assert count(session, PolicyDocument) == 0
        assert count(session, IntakeNote) == 0


def test_a_note_that_is_not_flagged_synthetic_is_refused_before_any_write(members, monkeypatch):
    from screening import demo

    original = demo.build_demo

    def real_looking():
        data = original()
        data["participants"][3]["intake_notes"][0]["synthetic"] = False
        return data

    monkeypatch.setattr(demo, "build_demo", real_looking)
    with Session(members) as session:
        with pytest.raises(ConflictError) as raised:
            seed_rag(session)
        assert raised.value.reason == "not_synthetic"
        assert count(session, IntakeNote) == 0
        assert count(session, PolicyDocument) == 0
