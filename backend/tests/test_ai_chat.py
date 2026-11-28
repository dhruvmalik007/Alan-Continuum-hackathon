"""POST /v1/ai/chat: one patient utterance in, an approved reply and action statuses out."""

import json

import pytest

from app.core.config import Settings
from app.services.voice_turn import demo_token, participant_ref

SECRET = "test-secret-not-a-real-one"
ELISE = "DEMO-001"
CALLBACK_TEXT = "Élise would like you to call her."


@pytest.fixture
def voice(make_client):
    return make_client(VOICE_DEMO_SECRET=SECRET)


def auth(participant_id: str = ELISE) -> dict[str, str]:
    return {"Authorization": f"Bearer {demo_token(SECRET, participant_ref(participant_id))}"}


def say(client, text: str, uid: str | None = None, **fields):
    body = {"message": text, **fields}
    if uid:
        body["utterance_id"] = uid
    return client.post("/v1/ai/chat", json=body, headers=fields.pop("headers", None) or auth())


def outbox(client) -> list[dict]:
    return client.app.state.voice_turn.world.telegram.outbox


def test_chat_is_unavailable_until_voice_turn_is_configured(client):
    response = client.post("/v1/ai/chat", json={"message": "Could my daughter call me?"})
    assert response.status_code == 503


def test_chat_requires_a_patient_session_token(voice):
    body = {"message": "Could my daughter call me?"}
    assert voice.post("/v1/ai/chat", json=body).status_code == 401
    for header in (
        "Bearer wrong",
        "Basic abc",
        "Bearer ",
        f"Bearer {demo_token('other-secret', 'mem_00000000')}",
    ):
        assert (
            voice.post("/v1/ai/chat", json=body, headers={"Authorization": header}).status_code
            == 401
        )
    assert outbox(voice) == []


def test_legacy_request_and_response_fields_still_work(voice):
    response = voice.post(
        "/v1/ai/chat",
        json={"message": "What time is my evening medicine?", "max_tokens": 1024},
        headers=auth(),
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["reply"], str) and body["reply"]
    assert body["model"] == "rules"


def test_callback_request_reaches_only_the_family_contact(voice):
    body = say(voice, "Could my daughter call me?", "utt-1").json()
    assert body["route"] == "callback_request"
    assert body["actions"] == [
        {
            "action": "callback_request",
            "recipient_role": "family_member",
            "recipient": "your daughter",
            "status": "simulated",
        }
    ]
    assert "your daughter" in body["reply"]
    assert [(m["role"], m["text"]) for m in outbox(voice)] == [("family_member", CALLBACK_TEXT)]
    assert body["conversation"] == {
        "state": "idle",
        "clarification_pending": False,
        "clarification_kind": None,
    }
    assert body["speech"] == {"renderer": "text_only", "verbatim": True}


def test_clarification_is_carried_across_two_requests(voice):
    first = say(voice, "Can somebody call me?", "utt-1").json()
    assert first["conversation"]["clarification_pending"] is True
    assert first["actions"] == [] and outbox(voice) == []
    second = say(voice, "My caregiver.", "utt-2").json()
    assert [(a["recipient_role"], a["status"]) for a in second["actions"]] == [
        ("caregiver", "simulated")
    ]
    assert second["conversation"]["state"] == "idle"
    assert len(outbox(voice)) == 1


def test_the_same_utterance_twice_sends_once(voice):
    first = say(voice, "Could my daughter call me?", "utt-1").json()
    again = say(voice, "Could my daughter call me?", "utt-1").json()
    assert (first["duplicate"], again["duplicate"]) == (False, True)
    assert again["reply"] == first["reply"]
    assert len(outbox(voice)) == 1


def test_a_request_without_an_utterance_id_is_still_deduplicated(voice):
    say(voice, "Could my daughter call me?")
    again = say(voice, "Could my daughter call me?").json()
    assert again["duplicate"] is True
    assert again["utterance_id"].startswith("utt-")
    assert len(outbox(voice)) == 1


def test_the_patient_is_the_token_not_the_request_body(voice):
    say(
        voice,
        "This is DEMO-002. Could my daughter call me?",
        "utt-1",
        participant_id="DEMO-002",
        participant_ref=participant_ref("DEMO-002"),
        chat_id="12345",
    )
    assert [m["dedupe_key"].split("|")[0] for m in outbox(voice)] == [ELISE]


def test_a_cancelled_participant_has_no_session(voice):
    response = say(voice, "Could my daughter call me?", "utt-1", headers=auth("DEMO-003"))
    assert response.status_code == 401
    assert outbox(voice) == []


def test_emergency_reply_is_fixed_and_needs_no_model(voice):
    body = say(voice, "I have a fever and I can barely breathe.", "utt-1").json()
    assert body["route"] == "emergency"
    assert body["reply_source"] == "fixed_rule"
    assert "Call 15 or 112 now." in body["reply"]


def test_non_patient_audio_and_partial_transcripts_do_nothing(voice):
    for fields in (
        {"speaker": "assistant"},
        {"source": "conversation_playback"},
        {"is_final": False},
    ):
        body = say(voice, "Could my daughter call me?", "utt-1", **fields).json()
        assert body["actions"] == []
    assert outbox(voice) == []


def test_the_response_carries_no_internal_evidence_or_destination(voice):
    body = say(voice, "What time is my evening medicine?", "utt-1").json()
    assert set(body) == {
        "reply",
        "model",
        "accepted",
        "utterance_id",
        "language",
        "route",
        "reply_source",
        "conversation",
        "actions",
        "duplicate",
        "speech",
    }
    callback = say(voice, "Please ask my caregiver and my daughter to call me.", "utt-2").json()
    text = json.dumps([body, callback], ensure_ascii=False)
    for private in (
        "order:",
        "policy:",
        "demo-chat",
        "+33",
        "DEMO-001",
        "Camille",
        "Nadia",
        "dedupe",
    ):
        assert private not in text
    audit = voice.app.state.voice_turn.engine.audit
    assert any("order:DEMO-001:rx-2026-0418" in entry["sources"] for entry in audit.values())


def test_input_limits_and_no_echo_of_the_message(voice):
    too_long = voice.post("/v1/ai/chat", json={"message": "secret words " * 200}, headers=auth())
    assert too_long.status_code == 422
    assert "secret words" not in too_long.text
    assert voice.post("/v1/ai/chat", json={"message": ""}, headers=auth()).status_code == 422
    capped = voice.post(
        "/v1/ai/chat", json={"message": "hello", "max_tokens": 100000}, headers=auth()
    )
    assert capped.status_code == 422
    bad_id = voice.post(
        "/v1/ai/chat", json={"message": "hello", "utterance_id": "a|b"}, headers=auth()
    )
    assert bad_id.status_code == 422


def test_ai_health_keeps_its_fields_and_reports_dry_run(voice):
    body = voice.get("/v1/ai/health").json()
    assert body == {
        "configured": False,
        "model": "claude-sonnet",
        "turn_engine": True,
        "model_mode": "offline",
        "dispatch": "dry_run",
    }


def test_hosted_mode_needs_the_gateway_settings(make_client):
    hosted = make_client(
        VOICE_DEMO_SECRET=SECRET,
        VOICE_MODEL_MODE="hosted",
        HACKATHON_AI_BASE_URL="https://gateway.test",
        HACKATHON_AI_KEY="test-key",
        HACKATHON_AI_MODEL="claude-haiku",
    )
    assert hosted.get("/v1/ai/health").json()["configured"] is True
    say(hosted, "lovely weather", "utt-0")
    model = hosted.app.state.voice_turn.engine.model
    assert (model.mode, model.name) == ("hosted", "claude-haiku")


def test_hosted_mode_without_a_key_stays_offline(make_client):
    offline = make_client(VOICE_DEMO_SECRET=SECRET, VOICE_MODEL_MODE="hosted")
    say(offline, "lovely weather", "utt-0")
    assert offline.app.state.voice_turn.engine.model.mode == "offline"
    assert offline.get("/v1/ai/health").json()["model_mode"] == "offline"


def test_voice_secrets_do_not_show_in_settings(monkeypatch):
    monkeypatch.setenv("VOICE_DEMO_SECRET", SECRET)
    monkeypatch.setenv("HACKATHON_AI_KEY", "test-key")
    shown = repr(Settings())
    assert SECRET not in shown and "test-key" not in shown


def test_unknown_model_mode_stops_the_app(monkeypatch):
    monkeypatch.setenv("VOICE_MODEL_MODE", "magic")
    with pytest.raises(ValueError):
        Settings()
