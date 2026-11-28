"""Internal handoff authorization and strict privacy contract."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_enrollment_profile import REF, enrollment, save

from app.core.config import Settings
from app.dependencies import get_settings
from app.models.intake import VoiceHandoff

URL = f"/v1/internal/members/{REF}/handoff"
SECRET = "fake-service-token-01234567890123456789"
HEADERS = {"X-Internal-Api-Token": SECRET}


@pytest.mark.parametrize("headers", [{}, {"X-Internal-Api-Token": "wrong"}])
def test_handoff_requires_service_token_before_database(make_client, headers):
    client = make_client(INTERNAL_API_TOKEN=SECRET)
    assert client.get(URL, headers=headers).status_code == 401


@pytest.fixture
def handoff_api(api, as_member, db_engine):
    from app.services.voice_turn import _screening

    _, pipeline, _ = _screening()
    payload = pipeline.handoff(
        {
            "participant_ref": REF,
            "participant_id": "DEMO-001",
            "record": {
                "participant_id": "DEMO-001",
                "identity": {
                    "language": "en",
                    "time_zone": "Europe/Paris",
                    "country": "FR",
                    "accessibility_aids": [],
                },
                "preferences": {
                    "checkin_methods": ["voice", "button"],
                    "checkin_time_local": "18:00",
                    "update_time_local": "20:00",
                },
            },
        }
    )
    assert save(api, as_member, enrollment()).status_code == 200
    api.app.dependency_overrides[get_settings] = lambda: Settings(internal_api_token=SECRET)
    with Session(db_engine) as session:
        session.add(
            VoiceHandoff(
                handoff_id="0" * 26,
                member_ref=REF,
                schema_version="voice-handoff/1.0",
                payload=payload,
                medication_plan_ref=payload["medication_plan_ref"],
                contact_plan_ref=payload["contact_plan_ref"],
            )
        )
        session.commit()
    return api, payload


def test_internal_handoff_returns_only_the_strict_contract(handoff_api):
    from screening.schema import VOICE_HANDOFF, validate

    api, payload = handoff_api
    response = api.get(URL, headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == payload
    assert validate(response.json(), VOICE_HANDOFF) == []
    assert set(response.json()) == set(VOICE_HANDOFF["properties"])


def test_cancelled_member_cannot_read_an_existing_handoff(handoff_api, as_member):
    api, _ = handoff_api
    assert (
        save(
            api,
            as_member,
            enrollment(consent={"participation": False, "notification_permission": False}),
        ).status_code
        == 200
    )
    assert api.get(URL, headers=HEADERS).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"language": "zz"},
        {"participant_ref": "mem_00000002"},
        {
            "checkin": {
                "methods": ["button"],
                "checkin_time_local": "18:00",
                "update_time_local": "20:00",
                "reply_options": [],
                "accessibility": [],
                "paused": False,
            }
        },
        {
            "checkin": {
                "methods": ["voice"],
                "checkin_time_local": "18:00",
                "update_time_local": "20:00",
                "reply_options": [],
                "accessibility": [],
                "paused": True,
            }
        },
        {"extra_private": "private-marker"},
    ],
)
def test_not_voice_ready_or_invalid_stored_handoff_is_404(handoff_api, db_engine, change):
    api, payload = handoff_api
    with Session(db_engine) as session:
        row = session.scalar(select(VoiceHandoff))
        row.payload = payload | change
        session.commit()
    response = api.get(URL, headers=HEADERS)
    assert response.status_code == 404
    assert "private-marker" not in response.text


def test_patient_bearer_cannot_read_internal_handoff(handoff_api, as_member):
    api, _ = handoff_api
    assert api.get(URL, headers=as_member(REF)).status_code == 401


def test_unknown_member_is_404(handoff_api):
    api, _ = handoff_api
    assert api.get("/v1/internal/members/mem_00000002/handoff", headers=HEADERS).status_code == 404


def test_profile_edit_supersedes_stale_handoff_even_when_still_pass(handoff_api, as_member):
    api, _ = handoff_api
    assert save(api, as_member, enrollment()).status_code == 200
    assert api.get(URL, headers=HEADERS).status_code == 404


def test_handoff_without_current_decision_is_404(handoff_api, db_engine):
    from app.models.intake import ScreeningDecision

    api, _ = handoff_api
    with Session(db_engine) as session:
        session.scalar(select(ScreeningDecision)).superseded_at = datetime.now(UTC)
        session.commit()
    assert api.get(URL, headers=HEADERS).status_code == 404


def test_nested_private_fields_are_refused(handoff_api, db_engine):
    api, payload = handoff_api
    with Session(db_engine) as session:
        session.scalar(select(VoiceHandoff)).payload = payload | {
            "emergency": payload["emergency"] | {"private_name": "private-marker"}
        }
        session.commit()
    response = api.get(URL, headers=HEADERS)
    assert response.status_code == 404
    assert "private-marker" not in response.text
