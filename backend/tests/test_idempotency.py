"""A scheduled purge must not depend on an incoming write (PR #22, open point 3)."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.idempotency import IdempotencyKey
from app.services import idempotency

REF = "mem_7e039585"


def _add_key(session: Session, *, expires_at: datetime) -> None:
    session.add(
        IdempotencyKey(
            member_ref=REF,
            key=str(uuid.uuid4()),
            request_hash="h",
            response={},
            expires_at=expires_at,
        )
    )
    session.commit()


def test_purge_expired_removes_only_the_expired_keys(db_engine):
    with Session(db_engine) as session:
        _add_key(session, expires_at=datetime.now(UTC) - timedelta(seconds=1))
        _add_key(session, expires_at=datetime.now(UTC) + timedelta(hours=1))
        removed = idempotency.purge_expired(session)
    assert removed == 1
    with Session(db_engine) as session:
        assert len(session.scalars(select(IdempotencyKey)).all()) == 1


def test_purge_expired_is_a_no_op_when_nothing_is_due(db_engine):
    with Session(db_engine) as session:
        _add_key(session, expires_at=datetime.now(UTC) + timedelta(hours=1))
        assert idempotency.purge_expired(session) == 0
    with Session(db_engine) as session:
        assert len(session.scalars(select(IdempotencyKey)).all()) == 1


def test_purge_expired_commits_on_its_own(db_engine):
    """Unlike `replay`, this runs with no other write in the same transaction."""
    with Session(db_engine) as session:
        _add_key(session, expires_at=datetime.now(UTC) - timedelta(seconds=1))
        idempotency.purge_expired(session)
    with Session(db_engine) as fresh:
        assert len(fresh.scalars(select(IdempotencyKey)).all()) == 0
