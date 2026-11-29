"""Administrative enrollment state. Clinical summaries stay on the device."""

from datetime import UTC, datetime, time
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Time,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.types import JsonColumn, SyntheticFlag


def utcnow() -> datetime:
    return datetime.now(UTC)


class AuditTimestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class MemberPreferences(SyntheticFlag, AuditTimestamps, Base):
    __tablename__ = "member_preferences"
    __table_args__ = (
        CheckConstraint(
            "home_list_status IN ('reconciled', 'explicitly_empty', 'unknown')",
            name="home_list_status",
        ),
        CheckConstraint("checkin_time_local < update_time_local", name="schedule_order"),
    )

    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"), primary_key=True)
    language: Mapped[str] = mapped_column(String(10), default="fr")
    time_zone: Mapped[str] = mapped_column(String(64), default="Europe/Paris")
    checkin_time_local: Mapped[time] = mapped_column(Time, default=time(18))
    update_time_local: Mapped[time] = mapped_column(Time, default=time(20))
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    notification_permission: Mapped[bool] = mapped_column(Boolean, default=False)
    microphone_permission: Mapped[bool] = mapped_column(Boolean, default=False)
    accessibility_aids: Mapped[list[str]] = mapped_column(JsonColumn, default=list)
    home_list_status: Mapped[str] = mapped_column(String(20), default="unknown")


class IntakeCase(SyntheticFlag, AuditTimestamps, Base):
    __tablename__ = "intake_cases"
    __table_args__ = (
        CheckConstraint(
            "independence_status IN ('independent', 'not_independent')", name="independence_status"
        ),
        CheckConstraint("entered_by_role IN ('patient', 'caregiver')", name="entered_by_role"),
        CheckConstraint("version > 0", name="positive_version"),
    )

    intake_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    independence_status: Mapped[str | None] = mapped_column(String(20))
    entered_by_role: Mapped[str] = mapped_column(String(10))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    evidence_ref: Mapped[str] = mapped_column(String(255))
    version: Mapped[int] = mapped_column(Integer)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Consent(SyntheticFlag, AuditTimestamps, Base):
    __tablename__ = "consents"
    __table_args__ = (
        CheckConstraint("kind IN ('participation', 'notification_permission')", name="kind"),
        CheckConstraint("status IN ('current', 'withdrawn')", name="status"),
        CheckConstraint("version > 0", name="positive_version"),
    )

    consent_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10))
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer)
    evidence_ref: Mapped[str] = mapped_column(String(255))


class ScreeningDecision(SyntheticFlag, AuditTimestamps, Base):
    __tablename__ = "screening_decisions"
    __table_args__ = (CheckConstraint("decision IN ('PASS', 'CANCEL')", name="decision"),)

    decision_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    intake_id: Mapped[str] = mapped_column(ForeignKey("intake_cases.intake_id"))
    decision: Mapped[str] = mapped_column(String(6))
    reason: Mapped[str] = mapped_column(String(80))
    evidence_refs: Mapped[list[str]] = mapped_column(JsonColumn)
    policy_version: Mapped[str] = mapped_column(String(30))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VoiceHandoff(SyntheticFlag, AuditTimestamps, Base):
    __tablename__ = "voice_handoffs"

    handoff_id: Mapped[str] = mapped_column(String(26), primary_key=True)
    member_ref: Mapped[str] = mapped_column(ForeignKey("members.member_ref"))
    schema_version: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict[str, Any]] = mapped_column(JsonColumn)
    medication_plan_ref: Mapped[str | None] = mapped_column(String(255))
    contact_plan_ref: Mapped[str | None] = mapped_column(String(255))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


for model in (IntakeCase, ScreeningDecision, VoiceHandoff):
    Index(
        f"uq_{model.__tablename__}_current_member",
        model.member_ref,
        unique=True,
        postgresql_where=model.superseded_at.is_(None),
        sqlite_where=model.superseded_at.is_(None),
    )

Index(
    "uq_consents_current_member_kind",
    Consent.member_ref,
    Consent.kind,
    unique=True,
    postgresql_where=text("status = 'current'"),
    sqlite_where=text("status = 'current'"),
)
Index("ix_intake_cases_member_ref_submitted_at", IntakeCase.member_ref, IntakeCase.submitted_at)
Index(
    "ix_screening_decisions_member_ref_decided_at",
    ScreeningDecision.member_ref,
    ScreeningDecision.decided_at.desc(),
)
