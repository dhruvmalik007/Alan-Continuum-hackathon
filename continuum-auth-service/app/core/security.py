"""Cognito/Amplify token verification and the claims the service trusts."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol
import hashlib
import secrets as compare

import jwt
from jwt import PyJWKClient

from app.core.config import Settings


class AuthError(Exception):
    """A token that cannot be trusted. The message is safe to return."""


@dataclass(frozen=True, repr=False)
class Claims:
    sub: str
    email: str
    name: str = ""

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> "Claims":
        sub = payload.get("sub")
        email = payload.get("email")
        token_use = payload.get("token_use")
        name = payload.get("name") or payload.get("given_name") or ""

        if not isinstance(sub, str) or not sub.strip():
            raise AuthError("Invalid token")
        if not isinstance(email, str) or "@" not in email:
            raise AuthError("Invalid token")
        if token_use != "id":
            raise AuthError("Invalid token")

        return cls(
            sub=sub.strip(),
            email=email.strip(),
            name=name.strip() if isinstance(name, str) else "",
        )

    def __repr__(self) -> str:
        # Claims are personal data. Keep them out of logs and tracebacks.
        return "Claims(sub='***', email='***', name='***')"


class TokenVerifier(Protocol):
    def verify(self, token: str) -> Claims: ...


class CognitoVerifier:
    """Verifies Cognito ID tokens against the user-pool JWKS."""

    def __init__(self, settings: Settings) -> None:
        self._issuer = settings.cognito_issuer
        self._audience = settings.cognito_client_id or None
        self._jwks = PyJWKClient(settings.cognito_jwks)

    def verify(self, token: str) -> Claims:
        try:
            signing_key = self._jwks.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                options={"verify_aud": self._audience is not None},
            )
        except Exception as exc:  # network/JWKS/format errors all mean "not trusted"
            raise AuthError("Invalid token") from exc
        return Claims.from_payload(payload)


class DevVerifier:
    """Local-only token check. Never enabled unless AUTH_MODE=dev."""

    def __init__(self, expected_token: str) -> None:
        self._expected = expected_token

    def verify(self, token: str) -> Claims:
        expected = self._expected
        # The frontend may scope the dev token to one member: "<token>:<member_ref>".
        # Each scope gets its own local user, so demo patients do not collide on
        # member_ref while the base token still authenticates the bootstrap.
        if not compare.compare_digest(token, expected) and not token.startswith(
            expected + ":"
        ):
            raise AuthError("Invalid token")
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
        return Claims(sub=f"dev-{digest}", email="dev@localhost", name="Dev")


def build_verifier(settings: Settings) -> TokenVerifier:
    if settings.auth_mode == "dev":
        if (
            settings.dev_auth_token is None
            or not settings.dev_auth_token.get_secret_value()
        ):
            raise RuntimeError("DEV_AUTH_TOKEN is required when AUTH_MODE=dev")
        return DevVerifier(settings.dev_auth_token.get_secret_value())
    return CognitoVerifier(settings)
