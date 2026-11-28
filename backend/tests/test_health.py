from fastapi.testclient import TestClient

from app.main import app


def test_health_shape(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    r = TestClient(app).get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body) == {"status", "build", "db"}
    assert body["db"] is False
