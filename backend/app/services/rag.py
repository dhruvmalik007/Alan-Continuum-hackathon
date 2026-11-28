"""Retrieval over the database, and the record of what an extraction run produced.

The search itself is `screening.rag`: this module only supplies its passages from the
database (one member at a time) and stores the result. A fact has no slot for
independence, consent, age or the decision, so nothing written here can change them.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.member import Member
from app.models.rag import (
    ExtractedFact,
    FactEvidence,
    IntakeNote,
    ModelCall,
    NotePassage,
    PolicyDocument,
    PolicyPassage,
    RagRun,
)
from app.services.pairing import new_id
from app.services.voice_turn import _screening

VALUE_LIMIT = ExtractedFact.__table__.c.value.type.length


def _rag():
    _screening()
    from screening import rag

    return rag


def latest_policy(session: Session) -> PolicyDocument | None:
    return session.scalars(
        select(PolicyDocument)
        .order_by(PolicyDocument.effective_date.desc(), PolicyDocument.created_at.desc())
        .limit(1)
    ).first()


class SqlPassageStore:
    """Answers `screening.rag.StoreIndex` from the database.

    The member scope is part of the query, so another member's notes are never loaded.
    """

    def __init__(self, session: Session) -> None:
        self.session = session

    def passages(self, scope: str, include_policy: bool) -> list:
        rag = _rag()
        rows = self.session.execute(
            select(NotePassage, IntakeNote)
            .join(IntakeNote, NotePassage.note_id == IntakeNote.note_id)
            .where(IntakeNote.member_ref == scope)
            .order_by(IntakeNote.doc_ref, NotePassage.position)
        ).all()
        found = [
            rag.Passage(
                note.doc_ref,
                passage.passage_ref,
                scope,
                note.note_date.isoformat(),
                passage.text,
                passage.start_offset,
                synthetic=note.synthetic,
            )
            for passage, note in rows
        ]
        policy = latest_policy(self.session) if include_policy else None
        if policy is not None:
            doc = f"policy:{policy.policy_id}/{policy.version}"
            for passage in self.session.scalars(
                select(PolicyPassage)
                .where(PolicyPassage.policy_doc_id == policy.policy_doc_id)
                .order_by(PolicyPassage.position)
            ):
                found.append(
                    rag.Passage(
                        doc,
                        passage.passage_ref,
                        rag.POLICY_SCOPE,
                        policy.effective_date.isoformat(),
                        passage.text,
                        0,
                    )
                )
        return found


def run_extraction(session: Session, member_ref: str, adapter, reviewer=None) -> RagRun:
    """Extract descriptive facts for one member from the stored notes and record the run."""
    if session.get(Member, member_ref) is None:
        raise NotFoundError("Membre introuvable.")
    rag = _rag()
    index = rag.StoreIndex(SqlPassageStore(session))
    passage_count = len(index.scoped(member_ref))
    result = rag.extract_facts(member_ref, index, adapter, reviewer)
    now = datetime.now(UTC)
    # A value that does not fit its column is refused, never silently cut.
    fits = [f for f in result["facts"] if len(f["value"]) <= VALUE_LIMIT]
    too_long = len(result["facts"]) - len(fits)
    # The exception class only: its message can quote the text that was sent.
    error_type = (result["adapter_error"] or "").partition(":")[0][:60] or None
    policy = latest_policy(session)
    run = RagRun(
        run_id=new_id(now),
        member_ref=member_ref,
        mode=result["mode"],
        review_mode=result["review_mode"],
        model=result["model"],
        policy_doc_id=policy.policy_doc_id if policy else None,
        passage_count=passage_count,
        fact_count=len(fits),
        rejected_count=len(result["rejected"]) + too_long,
        error_type=error_type,
        created_at=now,
    )
    session.add(run)
    session.flush()
    if result["mode"] == "hosted" and passage_count:
        session.add(
            ModelCall(
                call_id=new_id(now),
                run_id=run.run_id,
                purpose="extract",
                provider=getattr(adapter, "provider", "unknown"),
                model=result["model"],
                status="error" if error_type else "ok",
                error_type=error_type,
                passage_count=passage_count,
                created_at=now,
            )
        )
    for fact in fits:
        row = ExtractedFact(
            fact_id=new_id(now),
            run_id=run.run_id,
            field=fact["field"],
            value=fact["value"],
            assertion=fact["assertion"],
            clinical_status=fact["clinical_status"],
            resolution=fact["resolution"],
            created_at=now,
        )
        session.add(row)
        session.flush()
        for item in fact["evidence"]:
            session.add(
                FactEvidence(
                    evidence_id=new_id(now),
                    fact_id=row.fact_id,
                    passage_ref=item["passage_id"],
                    span_start=item["span"]["start"],
                    span_end=item["span"]["end"],
                    created_at=now,
                )
            )
    session.commit()
    return run
