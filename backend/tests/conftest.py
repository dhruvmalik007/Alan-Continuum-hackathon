import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.dependencies import get_session
from app.main import create_app
from app.models import Base
from app.services import tokens

SETTING_VARS = (
    "INTERNAL_API_TOKEN",
    "TELEGRAM_BOT_USERNAME",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "TELEGRAM_DISPATCH",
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
    "DEV_AUTH_ENABLED",
    "DEV_AUTH_SECRET",
    "VOICE_SERVICE_URL",
    "VOICE_DEMO_PATIENT",
    "AUTO_CREATE_SCHEMA",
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


DEV_SECRET = "test-only-dev-auth-secret-0123456789"


@pytest.fixture
def db_engine():
    """In-memory SQLite, shared by every thread of one test."""
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def api(make_client, db_engine):
    """The app with dev auth on, backed by the SQLite database."""
    client = make_client(DEV_AUTH_ENABLED="1", DEV_AUTH_SECRET=DEV_SECRET)

    def session():
        with Session(db_engine, expire_on_commit=False) as s:
            yield s

    client.app.dependency_overrides[get_session] = session
    return client


@pytest.fixture
def as_member():
    """Authorization headers for a member ref."""
    return lambda ref: {"Authorization": f"Bearer {tokens.mint(ref, DEV_SECRET)}"}
