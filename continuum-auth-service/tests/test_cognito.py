from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core import security
from app.core.config import Settings
from app.core.security import AuthError, CognitoVerifier

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()
KEY_ID = "test-key"


class FakeJwksClient:
    last_url: str | None = None

    def __init__(self, url: str) -> None:
        FakeJwksClient.last_url = url

    def get_signing_key_from_jwt(self, _: str) -> SimpleNamespace:
        return SimpleNamespace(key=PUBLIC_KEY)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url=None,
        auth_mode="cognito",
        cognito_region="eu-west-3",
        cognito_user_pool_id="eu-west-3_TestPool",
        cognito_client_id="client-test",
    )


@pytest.fixture(autouse=True)
def fake_jwks(monkeypatch):
    monkeypatch.setattr(security, "PyJWKClient", FakeJwksClient)


def id_token(settings: Settings, **overrides: object) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, object] = {
        "sub": "sub-jeanne",
        "email": "jeanne@example.test",
        "name": "Jeanne",
        "token_use": "id",
        "iss": settings.cognito_issuer,
        "aud": "client-test",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    payload.update(overrides)
    return jwt.encode(payload, PRIVATE_KEY, algorithm="RS256", headers={"kid": KEY_ID})


def test_cognito_verifier_accepts_a_signed_id_token(settings):
    claims = CognitoVerifier(settings).verify(id_token(settings))

    assert claims.sub == "sub-jeanne"
    assert claims.email == "jeanne@example.test"
    assert FakeJwksClient.last_url == settings.cognito_jwks


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "another-client"},
        {"iss": "https://cognito-idp.eu-west-3.amazonaws.com/wrong"},
        {"token_use": "access"},
        {"exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
    ],
)
def test_cognito_verifier_rejects_untrusted_tokens(settings, overrides):
    with pytest.raises(AuthError):
        CognitoVerifier(settings).verify(id_token(settings, **overrides))


def test_cognito_verifier_rejects_a_token_signed_by_another_key(settings):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(
        {
            "sub": "sub-other",
            "email": "other@example.test",
            "token_use": "id",
            "iss": settings.cognito_issuer,
            "aud": "client-test",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        other_key,
        algorithm="RS256",
        headers={"kid": KEY_ID},
    )

    with pytest.raises(AuthError):
        CognitoVerifier(settings).verify(token)
