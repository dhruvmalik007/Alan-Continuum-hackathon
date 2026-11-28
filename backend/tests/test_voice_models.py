"""Voice storage contains metadata only; clinical demo reports are guarded."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app.models import Base

VOICE_FIELDS = set(
    (
        "event_id schema_version member_ref session_id event_type timestamp is_final speaker "
        "source transcription_quality accepted reject_code route record_ref created_at updated_at"
    ).split()
)


def test_voice_schema_contains_metadata_and_never_transcripts():
    assert {"voice_sessions", "voice_events", "voice_event_actions", "symptom_reports"} <= set(
        Base.metadata.tables
    )
    assert set(Base.metadata.tables["voice_events"].columns.keys()) == VOICE_FIELDS
    assert not {"text", "transcript", "audio", "model_speech"} & VOICE_FIELDS


NOW = datetime(2026, 11, 28, tzinfo=UTC)
REF = "mem_00000001"


@pytest.fixture
def voice_connection(db_engine):
    with db_engine.begin() as conn:
        conn.execute(
            insert(Base.metadata.tables["members"]),
            {"member_ref": REF, "created_at": NOW, "updated_at": NOW},
        )
        conn.execute(
            insert(Base.metadata.tables["voice_sessions"]),
            dict(
                session_id="session-1",
                member_ref=REF,
                model_id="fake-model",
                deployment_version="test",
                started_at=NOW,
                status="active",
            ),
        )
        conn.execute(insert(Base.metadata.tables["voice_events"]), event_values())
    with db_engine.connect() as conn:
        yield conn
        conn.rollback()


def event_values():
    return dict(
        event_id="event-1",
        member_ref=REF,
        session_id="session-1",
        schema_version="patient-speech-event/1.0",
        event_type="patient_speech",
        timestamp=NOW,
        is_final=True,
        speaker="patient",
        source="patient_microphone_stt",
        accepted=True,
    )


@pytest.mark.parametrize(
    "table,values",
    [
        (
            "voice_sessions",
            dict(
                session_id="session-2",
                member_ref=REF,
                model_id="fake",
                deployment_version="test",
                started_at=NOW,
                status="magic",
            ),
        ),
        ("voice_events", event_values() | {"event_id": "event-2", "speaker": "assistant"}),
        ("voice_events", event_values() | {"event_id": "event-2", "source": "assistant_tts"}),
        ("voice_events", event_values() | {"event_id": "event-2", "transcription_quality": 1.1}),
        (
            "symptom_reports",
            dict(
                report_id="report-1",
                member_ref=REF,
                event_id="event-1",
                symptom_code="fake",
                assertion="affirmed",
                temporality="current",
                qualifiers={},
                data_class="reference_only",
            ),
        ),
    ],
)
def test_database_rejects_invalid_voice_metadata_and_real_clinical_reports(
    voice_connection, table, values
):
    with pytest.raises(IntegrityError):
        voice_connection.execute(insert(Base.metadata.tables[table]), values)
