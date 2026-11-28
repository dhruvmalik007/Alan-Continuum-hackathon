"""Contract section 4: the hackathon dev bearer and member access control."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.dependencies import MemberRef
from app.services import tokens

SECRET = "test-only-dev-auth-secret-0123456789"
REF = "mem_7e039585"
OTHER = "mem_00000001"


@pytest.fixture
def auth_client(make_client):
    client = make_client(DEV_AUTH_ENABLED="1", DEV_AUTH_SECRET=SECRET)

    @client.app.get("/members/{ref}")
    def member(ref: MemberRef) -> dict[str, str]:
        return {"ref": ref}

    return client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def mint(client, ref: str = REF) -> str:
    return client.post("/v1/auth/dev", json={"ref": ref}).json()["token"]


def test_dev_auth_is_disabled_by_default(client):
    for payload in ({"ref": REF}, {"ref": "nope"}, {}):
        r = client.post("/v1/auth/dev", json=payload)
        assert (r.status_code, r.json()["reason"]) == (404, "not_found")


@pytest.mark.parametrize("secret", [None, "", "too-short-secret"])
def test_enabling_dev_auth_needs_a_long_secret_and_does_not_print_it(monkeypatch, secret):
    monkeypatch.setenv("DEV_AUTH_ENABLED", "1")
    if secret is not None:
        monkeypatch.setenv("DEV_AUTH_SECRET", secret)
    with pytest.raises(ValidationError, match="DEV_AUTH_SECRET") as error:
        Settings()
    assert "too-short-secret" not in str(error.value)


def test_mint_returns_a_bearer_for_one_day(auth_client):
    r = auth_client.post("/v1/auth/dev", json={"ref": REF})
    body = r.json()
    assert r.status_code == 200
    assert body["token"].startswith("dev_")
    assert (body["token_type"], body["expires_in"]) == ("Bearer", 86400)
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"ref": "mem_7E039585"},
        {"ref": "mem_7e03958"},
        {"ref": "mem_7e0395855"},
        {"ref": "mem_7e039585\n"},
        {"ref": "usr_7e039585"},
        {"ref": 7},
        {"ref": REF, "role": "admin"},
    ],
)
def test_mint_rejects_bad_requests(auth_client, payload):
    assert auth_client.post("/v1/auth/dev", json=payload).status_code == 422


def test_token_subject_must_match_the_path(auth_client):
    headers = bearer(mint(auth_client))
    assert auth_client.get(f"/members/{REF}", headers=headers).json() == {"ref": REF}
    r = auth_client.get(f"/members/{OTHER}", headers=headers)
    assert (r.status_code, r.json()["reason"]) == (403, "wrong_subject")


@pytest.mark.parametrize("header", [None, "Basic abc", "Bearer", "Bearer nonsense"])
def test_missing_or_malformed_token_is_401(auth_client, header):
    headers = {"Authorization": header} if header else {}
    r = auth_client.get(f"/members/{REF}", headers=headers)
    assert r.status_code == 401
    assert r.json()["reason"] == "invalid_token"
    assert r.headers["www-authenticate"] == "Bearer"


def test_forged_tokens_are_401(auth_client):
    token = mint(auth_client)
    payload, signature = token.removeprefix("dev_").split(".")
    other_payload = mint(auth_client, OTHER).removeprefix("dev_").split(".")[0]
    forged = [
        f"dev_{other_payload}.{signature}",
        f"dev_{payload}.",
        f"{payload}.{signature}",
        tokens.mint(REF, "another-secret-another-secret-00000"),
    ]
    for candidate in forged:
        r = auth_client.get(f"/members/{REF}", headers=bearer(candidate))
        assert r.status_code == 401


def test_expired_token_is_401(auth_client):
    expired = tokens.mint(REF, SECRET, now=0)
    assert auth_client.get(f"/members/{REF}", headers=bearer(expired)).status_code == 401


def test_token_expires_exactly_after_its_lifetime():
    token = tokens.mint(REF, SECRET, now=1000)
    assert tokens.subject(token, SECRET, now=1000 + 86399) == REF
    assert tokens.subject(token, SECRET, now=1000 + 86400) is None


def test_disabling_dev_auth_revokes_dev_tokens(make_client):
    client = make_client(DEV_AUTH_SECRET=SECRET)

    @client.app.get("/members/{ref}")
    def member(ref: MemberRef) -> dict[str, str]:
        return {"ref": ref}

    r = client.get(f"/members/{REF}", headers=bearer(tokens.mint(REF, SECRET)))
    assert r.status_code == 401
