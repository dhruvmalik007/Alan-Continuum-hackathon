"""Contract section 3: every error uses the same envelope and carries the request id."""

import re

from fastapi import Depends
from pydantic import BaseModel

from app.dependencies import get_session

KEYS = {"detail", "reason", "request_id"}


class Body(BaseModel):
    age: int


def assert_envelope(response, status: int, reason: str) -> dict:
    body = response.json()
    assert response.status_code == status
    assert KEYS <= set(body) <= KEYS | {"hint"}
    assert body["reason"] == reason
    assert isinstance(body["detail"], str) and body["detail"]
    assert body["request_id"] == response.headers["x-request-id"]
    return body


def test_generated_request_id_is_prefixed(client):
    assert re.fullmatch(r"req_[0-9a-f]{32}", client.get("/health").headers["x-request-id"])


def test_unknown_route_uses_the_envelope(client):
    assert_envelope(client.get("/nope"), 404, "not_found")


def test_wrong_method_uses_the_envelope_and_keeps_allow(client):
    r = client.delete("/health")
    assert_envelope(r, 405, "method_not_allowed")
    assert r.headers["allow"] == "GET"


def test_invalid_payload_is_422_and_never_echoes_values(client):
    @client.app.post("/typed")
    def typed(body: Body):
        return {}

    r = client.post("/typed", json={"age": "zz-secret-value"})
    body = assert_envelope(r, 422, "invalid_payload")
    assert "zz-secret-value" not in r.text
    assert "age" in body["hint"]


def test_unparseable_json_is_400(client):
    @client.app.post("/typed")
    def typed(body: Body):
        return {}

    r = client.post("/typed", content=b"{zz-secret", headers={"Content-Type": "application/json"})
    assert_envelope(r, 400, "malformed_request")
    assert "zz-secret" not in r.text


def test_missing_database_is_503_not_configured(client):
    client.app.get("/needs-db")(lambda session=Depends(get_session): {})
    assert_envelope(client.get("/needs-db"), 503, "not_configured")


def test_unreachable_database_is_503(make_client):
    client = make_client(DATABASE_URL="postgresql://u:p@127.0.0.1:1/x")

    @client.app.get("/query")
    def query(session=Depends(get_session)):
        session.connection()

    assert_envelope(client.get("/query"), 503, "database_unavailable")


def test_crash_uses_the_envelope(client):
    @client.app.get("/boom")
    def boom():
        raise ValueError("zz-secret")

    r = client.get("/boom")
    assert_envelope(r, 500, "internal_error")
    assert "zz-secret" not in r.text
