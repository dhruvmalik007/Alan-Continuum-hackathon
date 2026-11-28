import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

SETTING_VARS = (
    "DATABASE_URL",
    "CORS_ORIGINS",
    "BUILD",
    "COMMIT_ID",
    "LOG_LEVEL",
    "ENABLE_DOCS",
    "VOICE_DEMO_SECRET",
    "VOICE_MODEL_MODE",
    "HACKATHON_AI_BASE_URL",
    "HACKATHON_AI_KEY",
    "HACKATHON_AI_MODEL",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Tests never depend on the developer's shell or .env file."""
    for name in SETTING_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def make_client(monkeypatch):
    """Build an isolated app from the given environment variables."""

    def factory(**env: str) -> TestClient:
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        return TestClient(create_app(Settings()))

    return factory


@pytest.fixture
def client(make_client):
    return make_client()
