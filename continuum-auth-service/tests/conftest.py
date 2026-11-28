import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import AuthError, Claims
from app.main import create_app

SETTING_VARS = (
    "DATABASE_URL",
    "AUTH_MODE",
    "COGNITO_REGION",
    "COGNITO_USER_POOL_ID",
    "COGNITO_CLIENT_ID",
    "COGNITO_JWKS_URL",
    "DEV_AUTH_TOKEN",
    "CORS_ORIGINS",
    "BUILD",
    "COMMIT_ID",
    "LOG_LEVEL",
    "AUTO_CREATE_SCHEMA",
    "ENABLE_DOCS",
)

CLAIMS = {
    "good-token": Claims(
        sub="sub-jeanne",
        email="jeanne@example.test",
        name="Jeanne",
    ),
    "other-token": Claims(
        sub="sub-marie",
        email="marie@example.test",
        name="Marie",
    ),
}


class FakeVerifier:
    def verify(self, token: str) -> Claims:
        try:
            return CLAIMS[token]
        except KeyError as exc:
            raise AuthError("Invalid token") from exc


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in SETTING_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def auth():
    return {"Authorization": "Bearer good-token"}


@pytest.fixture
def other_auth():
    return {"Authorization": "Bearer other-token"}


@pytest.fixture
def client():
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        auth_mode="dev",
        auto_create_schema=True,
        build="testbld",
    )
    return TestClient(create_app(settings=settings, verifier=FakeVerifier()))
