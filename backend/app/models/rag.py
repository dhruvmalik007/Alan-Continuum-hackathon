"""Retrieval state for the invented demo notes and the versioned pilot policy.

Free text lives only in `policy_*` (public wording) and in `intake_notes` /
`note_passages` (invented notes). Runs, facts and evidence point at passages by
reference and offset; `model_calls` records that a call happened, never what was
said, so nothing here can hold a prompt or a raw model reply.
"""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.intake import AuditTimestamps, utcnow

RUN_MODES = "'offline_fixture', 'hosted', 'none'"


class PolicyDocument(AuditTimestamps, Base):
    __tablename__ = "policy_documents"
    __table_args__ = (UniqueConstraint("policy_id", "version"),)

    policy_doc_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    policy_id: Mapped[str] = mapped_column(String(60))
    version: Mapped[str] = mapped_column(String(30))
    effective_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(255))
    checksum: Mapped[str] = mapped_column(String(64))


class PolicyPassage(AuditTimestamps, Base):
    __tablename__ = "policy_passages"
    __table_args__ = (UniqueConstraint("policy_doc_id", "position"),)

    passage_ref: Mapped[str] = mapped_column(String(255), primary_key=True)
    policy_doc_id: Mapped[str] = mapped_column(ForeignKey("policy_documents.policy_doc_id"))
    passage_key: Mapped[str] = mapped_column(String(30))
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255))
    text: Mapped[str] = mapped_column(Text)


class IntakeNote(AuditTimestamps, Base):
    __tablename__ = "intake_notes"
    # Free text in this table is allowed only because it is invented. A real note
    # cannot be inserted, so clinical text never reaches the cloud through here.
    __table_args__ = (CheckConstraint("synthetic", name="synthetic"),)

    note_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"), index=True)
    doc_ref: Mapped[str] = mapped_column(String(255), unique=True)
    note_date: Mapped[date] = mapped_column(Date)
    author_role: Mapped[str] = mapped_column(String(80))
    synthetic: Mapped[bool] = mapped_column(Boolean)
    text: Mapped[str] = mapped_column(Text)
    checksum: Mapped[str] = mapped_column(String(64))


class NotePassage(AuditTimestamps, Base):
    __tablename__ = "note_passages"
    __table_args__ = (
        UniqueConstraint("note_id", "position"),
        CheckConstraint("start_offset >= 0", name="start_offset"),
    )

    passage_ref: Mapped[str] = mapped_column(String(255), primary_key=True)
    note_id: Mapped[str] = mapped_column(ForeignKey("intake_notes.note_id"))
    position: Mapped[int] = mapped_column(Integer)
    start_offset: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class RagRun(Base):
    __tablename__ = "rag_runs"
    __table_args__ = (
        CheckConstraint(f"mode IN ({RUN_MODES})", name="mode"),
        CheckConstraint(f"review_mode IN ({RUN_MODES})", name="review_mode"),
        CheckConstraint(
            "passage_count >= 0 AND fact_count >= 0 AND rejected_count >= 0", name="counts"
        ),
    )

    run_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    mode: Mapped[str] = mapped_column(String(20))
    review_mode: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(100))
    policy_doc_id: Mapped[str | None] = mapped_column(ForeignKey("policy_documents.policy_doc_id"))
    passage_count: Mapped[int] = mapped_column(Integer)
    fact_count: Mapped[int] = mapped_column(Integer)
    rejected_count: Mapped[int] = mapped_column(Integer)
    # The exception class only: a message can quote the text that was sent.
    error_type: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExtractedFact(Base):
    __tablename__ = "extracted_facts"
    __table_args__ = (
        CheckConstraint(
            "field IN ('condition', 'symptom', 'allergy', 'procedure', 'support_need', "
            "'living_situation', 'accessibility_aid')",
            name="field",
        ),
        CheckConstraint("assertion IN ('affirmed', 'negated', 'uncertain')", name="assertion"),
        CheckConstraint(
            "clinical_status IN ('active', 'historical', 'remission', 'unknown')",
            name="clinical_status",
        ),
        CheckConstraint("resolution IN ('stated', 'reviewed', 'unknown')", name="resolution"),
    )

    fact_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("rag_runs.run_id"), index=True)
    field: Mapped[str] = mapped_column(String(30))
    value: Mapped[str] = mapped_column(String(255))
    assertion: Mapped[str] = mapped_column(String(10))
    clinical_status: Mapped[str] = mapped_column(String(10))
    resolution: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FactEvidence(Base):
    __tablename__ = "fact_evidence"
    __table_args__ = (CheckConstraint("span_start >= 0 AND span_end > span_start", name="span"),)

    evidence_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    fact_id: Mapped[str] = mapped_column(ForeignKey("extracted_facts.fact_id"), index=True)
    passage_ref: Mapped[str] = mapped_column(ForeignKey("note_passages.passage_ref"))
    span_start: Mapped[int] = mapped_column(Integer)
    span_end: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelCall(Base):
    __tablename__ = "model_calls"
    __table_args__ = (
        CheckConstraint("purpose IN ('extract', 'review')", name="purpose"),
        CheckConstraint("status IN ('ok', 'error')", name="status"),
        CheckConstraint("passage_count >= 0", name="passage_count"),
    )

    call_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("rag_runs.run_id"), index=True)
    purpose: Mapped[str] = mapped_column(String(10))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(10))
    error_type: Mapped[str | None] = mapped_column(String(60))
    passage_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


Index("ix_rag_runs_member_ref_created_at", RagRun.member_ref, RagRun.created_at)
