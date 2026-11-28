"""POST /v1/voice/turn: a recording in; her words, the approved reply and its audio out."""

import base64

import pytest

from app.controllers.voice import MAX_AUDIO_BYTES
from app.dependencies import get_speech
from app.services.speech import SpeechUnavailableError
from app.services.voice_turn import demo_token, participant_ref

SECRET = "test-secret-not-a-real-one"
ELISE = "DEMO-001"
RECORDING = b"RIFF\x00\x01\xfffake-recording"
SPOKEN = b"RIFF\x00\x02\xfefake-speech"
CALLBACK_TEXT = "Élise would like you to call her."
EMERGENCY = (
    "What you describe may be an emergency. I cannot examine you and I cannot call for you. "
    "Call 15 or 112 now."
)


class FakeSpeech:
    """Stands in for the speech worker. It hears what the test says it hears."""

    def __init__(self, heard: str = "Could my daughter call me?") -> None:
        self.heard = heard
        self.fail_transcribe = self.fail_synthesize = False
        self.transcribed: list[tuple[bytes, str | None]] = []
        self.spoken: list[str] = []

    def transcribe(self, audio: bytes, language: str | None = None) -> str:
        self.transcribed.append((audio, language))
        if self.fail_transcribe:
            raise SpeechUnavailableError
        return self.heard

    def synthesize(self, text: str) -> bytes:
        self.spoken.append(text)
        if self.fail_synthesize:
            raise SpeechUnavailableError
        return SPOKEN


@pytest.fixture
def speech():
    return FakeSpeech()


@pytest.fixture
def voice(make_client, speech):
    client = make_client(VOICE_DEMO_SECRET=SECRET, VOICE_SERVICE_URL="http://speech.test")
    client.app.dependency_overrides[get_speech] = lambda: speech
    return client


def auth(participant_id: str = ELISE) -> dict[str, str]:
    return {"Authorization": f"Bearer {demo_token(SECRET, participant_ref(participant_id))}"}


def send(client, recording: bytes = RECORDING, headers: dict | None = None, **params):
    headers = {"Content-Type": "audio/wav", **(auth() if headers is None else headers)}
    return client.post("/v1/voice/turn", content=recording, headers=headers, params=params)


def outbox(client) -> list[dict]:
    return client.app.state.voice_turn.world.telegram.outbox


def test_a_recording_becomes_a_callback_request_and_a_spoken_reply(voice, speech):
    response = send(voice, utterance_id="call-1-utt-1", language="en")

    assert response.status_code == 200
    body = response.json()
    assert body["heard"] == "Could my daughter call me?"
    assert body["turn"]["route"] == "callback_request"
    assert body["turn"]["utterance_id"] == "call-1-utt-1"
    assert body["turn"]["actions"] == [
        {
            "action": "callback_request",
            "recipient_role": "family_member",
            "recipient": "your daughter",
            "status": "simulated",
        }
    ]
    assert [(m["role"], m["text"]) for m in outbox(voice)] == [("family_member", CALLBACK_TEXT)]
    # The worker heard exactly the recording, and spoke exactly the approved reply.
    assert speech.transcribed == [(RECORDING, "en")]
    assert speech.spoken == [body["turn"]["reply"]]
    assert body["audio"] == {
        "media_type": "audio/wav",
        "base64": base64.b64encode(SPOKEN).decode(),
    }


def test_an_emergency_is_answered_with_the_fixed_sentence(voice, speech):
    speech.heard = "I uh I can barely breathe"

    body = send(voice, language="en").json()

    assert body["turn"]["route"] == "emergency"
    assert body["turn"]["reply"] == EMERGENCY
    assert speech.spoken == [EMERGENCY]
    assert {m["role"] for m in outbox(voice)} == {"family_member", "caregiver"}


def test_voice_turn_is_unavailable_until_both_parts_are_configured(make_client, client):
    assert send(client).status_code == 503
    no_worker = make_client(VOICE_DEMO_SECRET=SECRET)
    response = send(no_worker)
    assert response.status_code == 503
    assert response.json()["reason"] == "not_configured"


def test_nothing_is_transcribed_without_a_patient_session(voice, speech):
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic abc"}):
        assert send(voice, headers=headers).status_code == 401
    # An unauthenticated caller must not be able to spend the GPU.
    assert speech.transcribed == []
    assert outbox(voice) == []


def test_a_failed_transcription_is_a_503_and_nothing_is_sent(voice, speech):
    speech.fail_transcribe = True

    response = send(voice)

    assert response.status_code == 503
    assert response.json()["reason"] == "speech_unavailable"
    assert outbox(voice) == []
    assert speech.spoken == []


def test_the_reply_and_the_request_survive_a_failed_synthesis(voice, speech):
    speech.fail_synthesize = True

    response = send(voice, language="en")

    # The phone still gets the words and speaks them itself.
    assert response.status_code == 200
    body = response.json()
    assert body["audio"] is None
    assert "your daughter" in body["turn"]["reply"]
    assert len(outbox(voice)) == 1


def test_silence_asks_the_patient_to_say_it_again(voice, speech):
    speech.heard = ""

    body = send(voice, language="en").json()

    assert body["heard"] == ""
    assert body["turn"]["route"] == "repeat_request"
    assert speech.spoken == [body["turn"]["reply"]]
    assert outbox(voice) == []


def test_the_same_recording_sent_twice_asks_the_contact_once(voice):
    first = send(voice, language="en").json()
    again = send(voice, language="en").json()

    assert first["turn"]["duplicate"] is False
    assert again["turn"]["duplicate"] is True
    assert again["turn"]["utterance_id"] == first["turn"]["utterance_id"]
    assert len(outbox(voice)) == 1


def test_the_same_words_in_a_new_recording_are_a_new_utterance(voice, speech):
    speech.heard = "What time is my evening medicine?"

    first = send(voice, RECORDING, language="en").json()
    later = send(voice, RECORDING + b"-again", language="en").json()

    assert later["turn"]["duplicate"] is False
    assert later["turn"]["utterance_id"] != first["turn"]["utterance_id"]


def test_an_empty_or_oversized_recording_is_rejected_before_the_worker(voice, speech):
    assert send(voice, b"").status_code == 422
    assert send(voice, b"x" * (MAX_AUDIO_BYTES + 1)).status_code == 422
    assert send(voice, language="de").status_code == 422
    assert send(voice, utterance_id="bad id!").status_code == 422
    assert speech.transcribed == []


def test_a_very_long_transcript_is_cut_to_what_the_turn_accepts(voice, speech):
    speech.heard = "Could my daughter call me? " + "la " * 600

    body = send(voice, language="en").json()

    assert len(body["heard"]) == 1000
    assert body["turn"]["route"] == "callback_request"
