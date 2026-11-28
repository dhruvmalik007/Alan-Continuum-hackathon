"""Voice metadata at rest. Utterances, audio and generated speech are never columns."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.intake import AuditTimestamps
from app.models.types import JsonColumn


class VoiceSession(AuditTimestamps, Base):
    __tablename__ = "voice_sessions"
    __table_args__ = (CheckConstraint("status IN ('active', 'ended', 'failed')", name="status"),)

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    model_id: Mapped[str] = mapped_column(String(100))
    deployment_version: Mapped[str] = mapped_column(String(80))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10))


class VoiceEvent(AuditTimestamps, Base):
    __tablename__ = "voice_events"
    __table_args__ = (
        CheckConstraint("speaker = 'patient'", name="speaker"),
        CheckConstraint("source IN ('patient_microphone_stt', 'button', 'voice')", name="source"),
        CheckConstraint(
            "transcription_quality >= 0 AND transcription_quality <= 1", name="quality"
        ),
    )

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    schema_version: Mapped[str] = mapped_column(String(40))
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    session_id: Mapped[str] = mapped_column(ForeignKey("voice_sessions.session_id"))
    event_type: Mapped[str] = mapped_column(String(40))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_final: Mapped[bool] = mapped_column(Boolean)
    speaker: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(40))
    transcription_quality: Mapped[float | None] = mapped_column(Float)
    accepted: Mapped[bool] = mapped_column(Boolean)
    reject_code: Mapped[str | None] = mapped_column(String(80))
    route: Mapped[str | None] = mapped_column(String(40))
    record_ref: Mapped[str | None] = mapped_column(String(80))


class VoiceEventAction(AuditTimestamps, Base):
    __tablename__ = "voice_event_actions"
    __table_args__ = (UniqueConstraint("event_id", "action_type", "recipient_role"),)

    action_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("voice_events.event_id"))
    action_type: Mapped[str] = mapped_column(String(40))
    recipient_role: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(25))
    dedupe_key: Mapped[str] = mapped_column(String(255), unique=True)


class SymptomReport(AuditTimestamps, Base):
    __tablename__ = "symptom_reports"
    __table_args__ = (CheckConstraint("data_class = 'synthetic_demo'", name="synthetic_only"),)

    report_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    event_id: Mapped[str] = mapped_column(ForeignKey("voice_events.event_id"))
    symptom_code: Mapped[str] = mapped_column(String(80))
    assertion: Mapped[str] = mapped_column(String(20))
    temporality: Mapped[str] = mapped_column(String(20))
    qualifiers: Mapped[dict] = mapped_column(JsonColumn)
    onset: Mapped[str | None] = mapped_column(String(80))
    data_class: Mapped[str] = mapped_column(String(20))


Index(
    "ix_voice_sessions_member_ref_started_at",
    VoiceSession.member_ref,
    VoiceSession.started_at.desc(),
)
Index("ix_voice_events_member_ref_timestamp", VoiceEvent.member_ref, VoiceEvent.timestamp)
