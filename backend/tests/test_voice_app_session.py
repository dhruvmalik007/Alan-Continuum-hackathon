"""A signed-in app member may speak as one fictional patient, when the demo is set up for it.

The app's members have no screening file. For the demo, `VOICE_DEMO_PATIENT` names the
fictional participant whose file a signed-in member's call uses. It is off by default.
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.dependencies import get_speech
from app.services import tokens

VOICE_SECRET = "test-secret-not-a-real-one"
DEV_SECRET = "test-only-dev-auth-secret-0123456789"
# The app's own member reference: this person has no screening file.
MEMBER = "mem_7e039585"
CALLBACK_TEXT = "Élise would like you to call her."


def app_session(secret: str = DEV_SECRET, **mint) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens.mint(MEMBER, secret, **mint)}"}


def demo(**extra: str) -> dict[str, str]:
    return {
        "VOICE_DEMO_SECRET": VOICE_SECRET,
        "DEV_AUTH_ENABLED": "1",
        "DEV_AUTH_SECRET": DEV_SECRET,
        **extra,
    }


def ask(client, headers: dict[str, str]):
    return client.post(
        "/v1/ai/chat", json={"message": "Could my daughter call me?"}, headers=headers
    )


def outbox(client) -> list[str]:
    return [m["text"] for m in client.app.state.voice_turn.world.telegram.outbox]


def test_an_app_session_speaks_as_the_configured_demo_patient(make_client):
    client = make_client(**demo(VOICE_DEMO_PATIENT="DEMO-001"))

    response = ask(client, app_session())

    assert response.status_code == 200
    assert response.json()["route"] == "callback_request"
    assert outbox(client) == [CALLBACK_TEXT]


def test_an_app_session_is_refused_unless_a_demo_patient_is_configured(make_client):
    client = make_client(**demo())

    assert ask(client, app_session()).status_code == 401
    assert outbox(client) == []


def test_an_app_session_is_refused_when_dev_auth_is_off(make_client):
    # With dev auth off the signing secret is empty: a token signed with nothing
    # must not open the route.
    client = make_client(VOICE_DEMO_SECRET=VOICE_SECRET, VOICE_DEMO_PATIENT="DEMO-001")

    assert ask(client, app_session(secret="")).status_code == 401
    assert outbox(client) == []


@pytest.mark.parametrize(
    "headers",
    [
        app_session(secret="another-dev-auth-secret-0123456789abc"),
        app_session(now=0),  # expired long ago
        {"Authorization": "Bearer dev_not-a-token"},
        {"Authorization": f"Basic {tokens.mint(MEMBER, DEV_SECRET)}"},
    ],
)
def test_a_forged_expired_or_misplaced_app_session_is_refused(make_client, headers):
    client = make_client(**demo(VOICE_DEMO_PATIENT="DEMO-001"))

    assert ask(client, headers).status_code == 401
    assert outbox(client) == []


# DEMO-999 does not exist; DEMO-003 exists but was not enrolled (see screening/demo.py).
@pytest.mark.parametrize("participant", ["DEMO-999", "DEMO-003"])
def test_the_demo_patient_must_be_an_enrolled_participant(make_client, participant):
    client = make_client(**demo(VOICE_DEMO_PATIENT=participant))

    assert ask(client, app_session()).status_code == 503


def test_a_malformed_demo_patient_stops_the_app_at_startup(monkeypatch):
    monkeypatch.setenv("VOICE_DEMO_PATIENT", "elise")

    with pytest.raises(ValidationError):
        Settings()


def test_an_empty_demo_patient_means_none(monkeypatch):
    monkeypatch.setenv("VOICE_DEMO_PATIENT", "")

    assert Settings().voice_demo_patient is None


class HeardSpeech:
    """Stands in for the speech worker."""

    def transcribe(self, audio: bytes, language: str | None = None) -> str:
        return "Could my daughter call me?"

    def synthesize(self, text: str) -> bytes:
        return b"RIFFfake-speech"


def test_an_app_session_reaches_the_audio_route(make_client):
    client = make_client(
        **demo(VOICE_DEMO_PATIENT="DEMO-001", VOICE_SERVICE_URL="http://speech.test")
    )
    client.app.dependency_overrides[get_speech] = HeardSpeech

    response = client.post(
        "/v1/voice/turn",
        content=b"RIFFfake-recording",
        headers={"Content-Type": "audio/wav", **app_session()},
    )

    assert response.status_code == 200
    assert response.json()["heard"] == "Could my daughter call me?"
    assert outbox(client) == [CALLBACK_TEXT]
