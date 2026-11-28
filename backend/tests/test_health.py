from app.core.database import Database


def test_health_shape(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "build": "dev", "db": False}


def test_health_reports_database_up(client, monkeypatch):
    monkeypatch.setattr(Database, "ping", lambda self: True)
    assert client.get("/health").json()["db"] is True
    assert client.get("/health/ready").json() == {"status": "ok", "db": True}


def test_unreachable_database_does_not_raise(make_client):
    client = make_client(DATABASE_URL="postgresql://u:p@127.0.0.1:1/x")
    assert client.get("/health").json()["db"] is False


def test_liveness_ignores_database_and_readiness_does_not(client):
    assert client.get("/health/live").status_code == 200
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json() == {"status": "unavailable", "db": False}
