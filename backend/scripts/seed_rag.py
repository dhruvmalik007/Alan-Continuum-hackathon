"""Load the versioned pilot policy and the ten invented intake notes; never call a service.

Run from backend/: python -m scripts.seed_rag. Migrations and `scripts.seed_demo` must have
run first, because every note belongs to a seeded member.

A source that changed under an unchanged identity (same policy version, same note reference)
is refused, not overwritten: a stored run or fact quotes offsets into those exact words.
"""

import hashlib
import json
import logging
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Database
from app.core.errors import ConflictError
from app.models.member import Member
from app.models.rag import IntakeNote, NotePassage, PolicyDocument, PolicyPassage
from app.services.pairing import new_id
from app.services.voice_turn import _screening


def _checksum(value: object) -> str:
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _drift() -> ConflictError:
    return ConflictError(
        "Une source de récupération a changé sans nouvelle version.", reason="source_drift"
    )


def seed_rag(session: Session) -> dict[str, int]:
    _, pipeline, _ = _screening()
    from screening import REFERENCE_DATE, rag
    from screening.demo import build_demo

    policy = rag.load_policy()
    demo = build_demo()
    index = rag.build_index(demo, policy)
    now = datetime.fromisoformat(REFERENCE_DATE).replace(tzinfo=UTC)
    people = demo["participants"]
    refs = {p["participant_id"]: pipeline.participant_ref(p["participant_id"]) for p in people}
    known = set(
        session.scalars(select(Member.member_ref).where(Member.member_ref.in_(refs.values())))
    )
    if known != set(refs.values()):
        raise ConflictError(
            "Les membres de démonstration doivent exister avant les notes.",
            reason="members_not_seeded",
        )

    policy_checksum = _checksum(policy)
    stored = session.scalar(
        select(PolicyDocument).where(
            PolicyDocument.policy_id == policy["policy_id"],
            PolicyDocument.version == policy["version"],
        )
    )
    if stored is not None and stored.checksum != policy_checksum:
        raise _drift()

    notes = [
        (refs[person["participant_id"]], note, _checksum(note))
        for person in people
        for note in person["intake_notes"]
    ]
    if any(note.get("synthetic") is not True for _, note, _ in notes):
        raise ConflictError("Seule une note inventée peut être chargée.", reason="not_synthetic")
    existing = {
        n.doc_ref: n.checksum
        for n in session.scalars(
            select(IntakeNote).where(IntakeNote.doc_ref.in_([n["doc_id"] for _, n, _ in notes]))
        )
    }
    if any(existing.get(n["doc_id"], digest) != digest for _, n, digest in notes):
        raise _drift()

    by_doc: dict[str, list] = {}
    for passage in index.passages:
        by_doc.setdefault(passage.doc_id, []).append(passage)
    with session.begin_nested():
        if stored is None:
            document = PolicyDocument(
                policy_doc_id=new_id(now),
                policy_id=policy["policy_id"],
                version=policy["version"],
                effective_date=date.fromisoformat(policy["date"]),
                status=policy["status"],
                checksum=policy_checksum,
                created_at=now,
                updated_at=now,
            )
            session.add(document)
            session.flush()
            policy_passages = [p for p in index.passages if p.scope == rag.POLICY_SCOPE]
            for position, (source, passage) in enumerate(
                zip(policy["passages"], policy_passages, strict=True), start=1
            ):
                session.add(
                    PolicyPassage(
                        passage_ref=passage.passage_id,
                        policy_doc_id=document.policy_doc_id,
                        passage_key=source["id"],
                        position=position,
                        title=source["title"],
                        text=passage.text,
                        created_at=now,
                        updated_at=now,
                    )
                )
        for member_ref, note, digest in notes:
            if note["doc_id"] in existing:
                continue
            row = IntakeNote(
                note_id=new_id(now),
                member_ref=member_ref,
                doc_ref=note["doc_id"],
                note_date=date.fromisoformat(note["date"]),
                author_role=note["author_role"],
                synthetic=note["synthetic"],
                text=note["text"],
                checksum=digest,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.flush()
            for position, passage in enumerate(by_doc[note["doc_id"]], start=1):
                session.add(
                    NotePassage(
                        passage_ref=passage.passage_id,
                        note_id=row.note_id,
                        position=position,
                        start_offset=passage.start,
                        text=passage.text,
                        created_at=now,
                        updated_at=now,
                    )
                )
        session.flush()
    session.commit()

    doc_refs = [n["doc_id"] for _, n, _ in notes]
    note_ids = select(IntakeNote.note_id).where(IntakeNote.doc_ref.in_(doc_refs))
    policy_doc = select(PolicyDocument.policy_doc_id).where(
        PolicyDocument.policy_id == policy["policy_id"],
        PolicyDocument.version == policy["version"],
    )
    return {
        "policy_documents": session.scalar(
            select(func.count())
            .select_from(PolicyDocument)
            .where(PolicyDocument.policy_doc_id.in_(policy_doc))
        ),
        "policy_passages": session.scalar(
            select(func.count())
            .select_from(PolicyPassage)
            .where(PolicyPassage.policy_doc_id.in_(policy_doc))
        ),
        "intake_notes": session.scalar(
            select(func.count()).select_from(IntakeNote).where(IntakeNote.doc_ref.in_(doc_refs))
        ),
        "note_passages": session.scalar(
            select(func.count()).select_from(NotePassage).where(NotePassage.note_id.in_(note_ids))
        ),
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    if settings.database_url is None:
        logging.getLogger("continuum.seed").error("DATABASE_URL is not set; nothing seeded")
        return 1
    database = Database(settings.database_url.get_secret_value())
    with database.session() as session:
        counts = seed_rag(session)
    logging.getLogger("continuum.seed").info("Retrieval seed: %s", counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
