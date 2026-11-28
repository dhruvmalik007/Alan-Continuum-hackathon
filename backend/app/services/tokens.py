"""Hackathon dev bearer tokens: `dev_<claims>.<HMAC-SHA256>`, signed with DEV_AUTH_SECRET.

Alan SSO replaces this in production; callers only rely on "token -> subject".
"""

import base64
import hashlib
import hmac
import json
import time

PREFIX = "dev_"
LIFETIME_SECONDS = 86400


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _sign(claims: str, secret: str) -> str:
    return _encode(hmac.new(secret.encode(), (PREFIX + claims).encode(), hashlib.sha256).digest())


def mint(ref: str, secret: str, now: float | None = None) -> str:
    issued = int(time.time() if now is None else now)
    claims = _encode(json.dumps({"sub": ref, "exp": issued + LIFETIME_SECONDS}).encode())
    return f"{PREFIX}{claims}.{_sign(claims, secret)}"


def subject(token: str, secret: str, now: float | None = None) -> str | None:
    """The member ref of a genuine, unexpired token, else None."""
    claims, _, signature = token.removeprefix(PREFIX).partition(".")
    if not token.startswith(PREFIX) or not hmac.compare_digest(
        signature.encode(), _sign(claims, secret).encode()
    ):
        return None
    # The signature matched, so the claims are exactly what `mint` wrote.
    data = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
    current = time.time() if now is None else now
    return data["sub"] if current < data["exp"] else None
