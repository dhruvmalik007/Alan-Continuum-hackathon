import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.main import create_app

from conftest import FakeVerifier

POSTGRES_URL = os.getenv("AUTH_TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="set AUTH_TEST_POSTGRES_URL to a disposable PostgreSQL database",
)


def test_postgres_migration_and_state_api(monkeypatch):
    assert POSTGRES_URL
    engine = create_engine(POSTGRES_URL)
    with engine.begin() as connection:
        connection.execute(
            text(
                "DROP TABLE IF EXISTS auth_app_states, auth_sessions, "
                "auth_users, alembic_version CASCADE"
            )
        )

    monkeypatch.setenv("DATABASE_URL", POSTGRES_URL)
    command.upgrade(Config("alembic.ini"), "head")

    settings = Settings(
        database_url=POSTGRES_URL,
        auth_mode="dev",
        auto_create_schema=False,
    )
    client = TestClient(create_app(settings=settings, verifier=FakeVerifier()))
    auth = {"Authorization": "Bearer good-token"}

    synced = client.post(
        "/v1/session",
        headers=auth,
        json={"member_ref": "mem_7e039585", "display_name": "Jeanne"},
    )
    assert synced.status_code == 200
    assert synced.json()["state"]["version"] == 1

    updated = client.put(
        "/v1/state",
        headers=auth,
        json={"data": {"step": "profile", "medications": ["Kardégic"]}, "version": 1},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2

    current = client.get("/v1/state", headers=auth)
    assert current.json()["data"]["medications"] == ["Kardégic"]

    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT version FROM auth_app_states")).scalar_one()
            == 2
        )
