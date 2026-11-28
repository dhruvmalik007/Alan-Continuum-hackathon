import json
import logging

import pytest
from fastapi import Depends
from pydantic import ValidationError

from app.core.config import Settings
from app.core.database import Database, normalize_url
from app.core.logging import JsonFormatter
from app.dependencies import get_session


def test_build_is_shortened_and_build_wins_over_commit_id(monkeypatch):
    monkeypatch.setenv("COMMIT_ID", "abcdef1234567890")
    assert Settings().build == "abcdef1"
    monkeypatch.setenv("BUILD", "1234567890")
    assert Settings().build == "1234567"


def test_secrets_are_masked(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:hunter2@host/db")
    assert "hunter2" not in repr(Settings())


def test_invalid_log_level_fails_at_startup(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "loud")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("prefix", ["postgres://", "postgresql://"])
def test_database_url_uses_psycopg(prefix):
    assert normalize_url(prefix + "u@h/db") == "postgresql+psycopg://u@h/db"


def test_engine_is_reused_and_hides_parameters():
    database = Database("postgresql://u:p@127.0.0.1:1/x")
    assert database.engine is database.engine
    assert database.engine.hide_parameters is True
    database.dispose()


def test_session_dependency_answers_503_without_database(client):
    client.app.get("/needs-db")(lambda session=Depends(get_session): {})
    r = client.get("/needs-db")
    assert r.status_code == 503
    assert r.json() == {"detail": "Database is not configured"}


def test_cors_origins_are_applied(make_client):
    client = make_client(CORS_ORIGINS="http://a.test, http://b.test")
    allowed = client.get("/health", headers={"Origin": "http://b.test"})
    assert allowed.headers["access-control-allow-origin"] == "http://b.test"
    refused = client.get("/health", headers={"Origin": "http://evil.test"})
    assert "access-control-allow-origin" not in refused.headers


def test_docs_can_be_disabled(make_client):
    client = make_client(ENABLE_DOCS="false")
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_request_id_is_kept_when_safe_and_replaced_otherwise(client):
    assert (
        client.get("/health", headers={"X-Request-ID": "abc-1"}).headers["x-request-id"] == "abc-1"
    )
    replaced = client.get("/health", headers={"X-Request-ID": "bad id!"}).headers["x-request-id"]
    assert replaced != "bad id!" and len(replaced) == 32


def test_crash_leaks_nothing_and_keeps_cors(client, caplog):
    @client.app.get("/boom/{item}")
    def boom(item: str):
        raise ValueError("patient has symptom X")

    with caplog.at_level(logging.INFO):
        r = client.get("/boom/mem_123?note=zz-query-secret", headers={"Origin": "http://a.test"})

    assert r.status_code == 500
    assert r.json() == {"detail": "Internal server error"}
    assert r.headers["access-control-allow-origin"] == "*"
    logs = "\n".join(
        JsonFormatter().format(rec) for rec in caplog.records if rec.name.startswith("continuum")
    )
    assert "ValueError" in logs and "/boom/{item}" in logs
    for private in ("symptom X", "mem_123", "zz-query-secret"):
        assert private not in logs


def test_log_lines_are_json():
    record = logging.LogRecord("continuum", logging.INFO, "", 0, "hello %s", ("world",), None)
    assert json.loads(JsonFormatter().format(record))["msg"] == "hello world"
