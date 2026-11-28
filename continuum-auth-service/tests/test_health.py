from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

from conftest import FakeVerifier


def test_health_reports_build_database_and_auth_mode(client):
    body = client.get("/health").json()

    assert body == {
        "status": "ok",
        "build": "testbld",
        "db": True,
        "auth_mode": "dev",
    }


def test_health_reports_database_down_without_leaking_errors():
    app = create_app(
        settings=Settings(database_url=None, auth_mode="dev", build="no-db"),
        verifier=FakeVerifier(),
    )
    body = TestClient(app).get("/health").json()

    assert body["status"] == "ok"
    assert body["db"] is False
    assert body["auth_mode"] == "dev"


def test_database_routes_answer_503_without_a_database(auth):
    app = create_app(
        settings=Settings(database_url=None, auth_mode="dev"),
        verifier=FakeVerifier(),
    )
    response = TestClient(app).post("/v1/session", headers=auth, json={})

    assert response.status_code == 503
    assert response.json()["detail"] == "Database is not configured"
