"""Idempotency-Key (contract section 3): a replay returns the first response for 24 h.

Nothing here commits: the caller stores the key in the same transaction as its write.
"""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.models.idempotency import IdempotencyKey

LIFETIME = timedelta(hours=24)


def utcnow() -> datetime:
    return datetime.now(UTC)


def fingerprint(operation: str, body: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([operation, body], sort_keys=True).encode()).hexdigest()


def replay(session: Session, member_ref: str, key: UUID, request_hash: str) -> dict | None:
    """The stored response for this key, if any. Also purges expired keys."""
    session.execute(delete(IdempotencyKey).where(IdempotencyKey.expires_at <= utcnow()))
    row = session.get(IdempotencyKey, (member_ref, str(key)))
    if row is None:
        return None
    if row.request_hash != request_hash:
        raise ConflictError(
            "Cette requête a déjà été utilisée avec un autre contenu.",
            reason="idempotency_conflict",
        )
    return row.response


def remember(
    session: Session, member_ref: str, key: UUID, request_hash: str, response: dict
) -> None:
    session.add(
        IdempotencyKey(
            member_ref=member_ref,
            key=str(key),
            request_hash=request_hash,
            response=response,
            expires_at=utcnow() + LIFETIME,
        )
    )


def purge_expired(session: Session) -> int:
    """Delete every expired key, for every member. Commits on its own: unlike `replay`,
    this is meant to run with no write of its own, on a schedule independent of traffic."""
    result = session.execute(delete(IdempotencyKey).where(IdempotencyKey.expires_at <= utcnow()))
    session.commit()
    return result.rowcount
