import sys
import types

from fastapi.testclient import TestClient

from app.main import app, create_app


def test_ai_health_is_available_on_factory_app(monkeypatch):
    monkeypatch.delenv("HACKATHON_AI_BASE_URL", raising=False)
    monkeypatch.delenv("HACKATHON_AI_KEY", raising=False)
    response = TestClient(create_app()).get("/v1/ai/health")
    assert response.status_code == 200
    assert response.json() == {"configured": False, "model": "claude-sonnet"}


def test_ai_health_reports_configuration(monkeypatch):
    monkeypatch.setenv("HACKATHON_AI_BASE_URL", "https://gateway.test")
    monkeypatch.setenv("HACKATHON_AI_KEY", "test-key")
    body = TestClient(app).get("/v1/ai/health").json()
    assert body == {"configured": True, "model": "claude-sonnet"}


def test_ai_chat_returns_503_without_configuration(monkeypatch):
    monkeypatch.delenv("HACKATHON_AI_BASE_URL", raising=False)
    monkeypatch.delenv("HACKATHON_AI_KEY", raising=False)
    r = TestClient(app).post("/v1/ai/chat", json={"message": "bonjour"})
    assert r.status_code == 503


def test_ai_chat_calls_claude_through_the_gateway(monkeypatch):
    monkeypatch.setenv("HACKATHON_AI_BASE_URL", "https://gateway.test")
    monkeypatch.setenv("HACKATHON_AI_KEY", "test-key")

    class Block:
        type = "text"
        text = "bonjour"

    class Messages:
        def create(self, **kwargs):
            assert kwargs["model"] == "claude-sonnet"
            assert kwargs["max_tokens"] == 1024
            assert kwargs["messages"] == [{"role": "user", "content": "bonjour"}]
            return types.SimpleNamespace(content=[Block()])

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs == {"base_url": "https://gateway.test", "api_key": "test-key"}
            self.messages = Messages()

    fake = types.ModuleType("anthropic")
    fake.Anthropic = FakeClient
    monkeypatch.setitem(sys.modules, "anthropic", fake)

    r = TestClient(app).post("/v1/ai/chat", json={"message": "bonjour"})
    assert r.status_code == 200
    assert r.json() == {"reply": "bonjour", "model": "claude-sonnet"}


def test_ai_chat_returns_502_when_the_gateway_fails(monkeypatch):
    monkeypatch.setenv("HACKATHON_AI_BASE_URL", "https://gateway.test")
    monkeypatch.setenv("HACKATHON_AI_KEY", "test-key")

    class FakeClient:
        def __init__(self, **kwargs):
            raise RuntimeError("boom")

    fake = types.ModuleType("anthropic")
    fake.Anthropic = FakeClient
    monkeypatch.setitem(sys.modules, "anthropic", fake)

    r = TestClient(app).post("/v1/ai/chat", json={"message": "bonjour"})
    assert r.status_code == 502
