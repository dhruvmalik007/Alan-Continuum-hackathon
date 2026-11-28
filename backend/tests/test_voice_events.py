"""Service-only speech ingestion; only accepted metadata reaches storage."""

import pytest

URL = "/v1/voice/events"
SECRET = "fake-internal-service-token-0123456789"
HEADERS = {"X-Internal-Api-Token": SECRET}


def event(**changes):
    return (
        dict(
            schema_version="patient-speech-event/1.0",
            event_id="event-1",
            participant_ref="mem_7e039585",
            session_id="session-1",
            timestamp="2026-11-28T12:00:00Z",
            is_final=True,
            speaker="patient",
            source="patient_microphone_stt",
            text="Could my daughter call me?",
            transcription_quality=0.94,
        )
        | changes
    )


@pytest.mark.parametrize("headers", [{}, {"X-Internal-Api-Token": "wrong"}])
def test_voice_events_requires_internal_service_auth_before_validation(make_client, headers):
    client = make_client(INTERNAL_API_TOKEN=SECRET)
    assert client.post(URL, json={"invalid": "private-marker"}, headers=headers).status_code == 401


@pytest.fixture
def voice_api(api, as_member, db_engine):
    from datetime import UTC, datetime

    from pydantic import SecretStr
    from sqlalchemy.orm import Session
    from test_enrollment_profile import enrollment, save

    from app.dependencies import get_settings
    from app.models.voice import VoiceSession

    assert save(api, as_member, enrollment()).status_code == 200
    with Session(db_engine) as session:
        session.add(
            VoiceSession(
                session_id="session-1",
                member_ref="mem_7e039585",
                model_id="fake",
                deployment_version="test",
                started_at=datetime.now(UTC),
                status="active",
            )
        )
        session.commit()
    api.app.dependency_overrides[get_settings] = lambda: api.app.state.settings.model_copy(
        update={"internal_api_token": SecretStr(SECRET)}
    )
    return api


@pytest.mark.parametrize(
    "change,code",
    [
        ({"is_final": False}, "partial_transcript"),
        ({"speaker": "assistant"}, "speaker_not_patient"),
        ({"source": "assistant_tts"}, "not_patient_microphone"),
        ({"session_id": "not-bound"}, "session_not_bound_to_patient"),
    ],
)
def test_rejected_speech_has_a_distinct_code_and_no_database_effect(
    voice_api, db_engine, change, code
):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models.voice import VoiceEvent, VoiceEventAction

    response = voice_api.post(URL, json=event(**change), headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["accepted"] is False
    assert response.json()["reject_code"] == code
    with Session(db_engine) as session:
        assert not session.scalars(select(VoiceEvent)).all()
        assert not session.scalars(select(VoiceEventAction)).all()


def test_accepted_speech_persists_only_route_and_actions_and_replays_once(voice_api, db_engine):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models.voice import SymptomReport, VoiceEvent, VoiceEventAction

    payload = event(text="I can barely breathe. private-marker")
    first = voice_api.post(URL, json=payload, headers=HEADERS)
    assert first.status_code == 200
    assert first.json()["accepted"] is True
    assert first.json()["route"] == "emergency"
    assert len(first.json()["actions"]) == 2
    replay = voice_api.post(URL, json=payload, headers=HEADERS)
    assert replay.json() == first.json() | {"duplicate": True}
    with Session(db_engine) as session:
        rows = session.scalars(select(VoiceEvent)).all()
        assert len(rows) == 1 and rows[0].route == "emergency"
        assert len(session.scalars(select(VoiceEventAction)).all()) == 2
        assert not session.scalars(select(SymptomReport)).all()
        for row in rows:
            assert "private-marker" not in str(
                {c.name: getattr(row, c.name) for c in row.__table__.columns}
            )
    assert "private-marker" not in first.text


def test_cancelled_participant_is_rejected_even_for_a_replay(voice_api, as_member, db_engine):
    from test_enrollment_profile import enrollment, save

    assert voice_api.post(URL, json=event(), headers=HEADERS).json()["accepted"] is True
    assert (
        save(
            voice_api,
            as_member,
            enrollment(consent={"participation": False, "notification_permission": False}),
        ).status_code
        == 200
    )
    response = voice_api.post(URL, json=event(), headers=HEADERS)
    assert response.json()["reject_code"] == "participant_not_enrolled"
    assert response.json()["accepted"] is False


def test_unknown_fields_are_rejected_without_echoing_them(voice_api):
    response = voice_api.post(URL, json=event(transcript="private-marker"), headers=HEADERS)
    assert response.status_code == 422
    assert "private-marker" not in response.text


def test_closed_and_wrong_member_sessions_are_refused(voice_api, db_engine):
    from sqlalchemy.orm import Session

    from app.models.voice import VoiceSession

    with Session(db_engine) as session:
        session.get(VoiceSession, "session-1").status = "ended"
        session.commit()
    assert (
        voice_api.post(URL, json=event(), headers=HEADERS).json()["reject_code"]
        == "session_not_bound_to_patient"
    )
    assert (
        voice_api.post(URL, json=event(participant_ref="mem_00000002"), headers=HEADERS).json()[
            "reject_code"
        ]
        == "session_not_bound_to_patient"
    )


def test_authorized_actions_queue_a_reference_only_delivery_once(voice_api, db_engine):
    from datetime import UTC, datetime

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models.enrollment_support import Contact, NotificationDelivery

    with Session(db_engine) as session:
        session.add(
            Contact(
                contact_id="1" * 26,
                member_ref="mem_7e039585",
                role="family_member",
                full_name="Fictif",
                relationship="daughter",
                phone_e164="+33639980001",
                uses_telegram=True,
                sharing_authorized=True,
                recipient_opt_in=True,
                bot_started_at=datetime.now(UTC),
                sharing_scope=["callback_request"],
            )
        )
        session.commit()
    first = voice_api.post(URL, json=event(), headers=HEADERS)
    assert first.json()["actions"][0]["status"] == "pending"
    voice_api.post(URL, json=event(), headers=HEADERS)
    with Session(db_engine) as session:
        rows = session.scalars(select(NotificationDelivery)).all()
        assert len(rows) == 1
        assert rows[0].dedupe_key == "mem_7e039585|event-1|" + "1" * 26 + "|callback_request"


@pytest.mark.parametrize("denial", ["notification_permission", "scope"])
def test_notification_permission_and_scope_are_rechecked(voice_api, db_engine, denial):
    from datetime import UTC, datetime

    from sqlalchemy.orm import Session

    from app.models.enrollment_support import Contact
    from app.models.intake import MemberPreferences

    with Session(db_engine) as session:
        if denial == "notification_permission":
            session.get(MemberPreferences, "mem_7e039585").notification_permission = False
        session.add(
            Contact(
                contact_id="1" * 26,
                member_ref="mem_7e039585",
                role="family_member",
                full_name="Fictif",
                relationship="daughter",
                phone_e164="+33639980001",
                uses_telegram=True,
                sharing_authorized=True,
                recipient_opt_in=True,
                bot_started_at=datetime.now(UTC),
                sharing_scope=[] if denial == "scope" else ["contact_request"],
            )
        )
        session.commit()
    response = voice_api.post(URL, json=event(), headers=HEADERS)
    assert response.json()["actions"][0]["status"] == "not_authorized"
