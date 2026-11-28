"""Pairing uses the authenticated member and stores only a single-use token hash."""

import hashlib
import re
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dependencies import get_session
from app.models import Base

REF = "mem_00000001"
OTHER = "mem_00000002"
URL = "/v1/relatives/pair"
BODY = {"member_ref": REF, "display_name": "Jeanne fictive"}


def test_pair_returns_a_deep_link_and_persists_only_the_hash(api, as_member, db_engine):
    response = api.post(URL, json=BODY, headers=as_member(REF))
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"code", "deep_link", "paired", "configured", "detail"}
    assert re.fullmatch(r"[A-Za-z0-9_-]{32,64}", body["code"])
    assert body["paired"] is False
    table = Base.metadata.tables["telegram_invitations"]
    with db_engine.connect() as conn:
        row = conn.execute(select(table)).mappings().one()
        assert row["member_ref"] == REF
        assert row["contact_role"] == "family_member"
        assert re.fullmatch(r"[0-7][0-9A-HJKMNP-TV-Z]{25}", row["invitation_id"])
        assert row["token_hash"] == hashlib.sha256(body["code"].encode()).hexdigest()
        assert row["used_at"] is None
        assert row["expires_at"] > row["created_at"]
        assert body["code"] not in repr(dict(row))
        assert BODY["display_name"] not in repr(dict(row))
    assert response.headers["cache-control"] == "no-store"


def test_pair_requires_matching_authentication_before_database(make_client, as_member):
    client = make_client()
    assert client.post(URL, json=BODY).status_code == 401


def test_pair_rejects_another_members_token(api, as_member):
    assert api.post(URL, json=BODY, headers=as_member(OTHER)).status_code == 403


def test_configured_pair_returns_a_valid_telegram_start_link(make_client, db_engine, as_member):
    client = make_client(
        DEV_AUTH_ENABLED="1",
        DEV_AUTH_SECRET="test-only-dev-auth-secret-0123456789",
        TELEGRAM_BOT_USERNAME="continuum_test_bot",
    )

    def session():
        with Session(db_engine) as s:
            yield s

    client.app.dependency_overrides[get_session] = session
    response = client.post(URL, json=BODY, headers=as_member(REF))
    assert response.status_code == 200
    body = response.json()
    link = urlsplit(body["deep_link"])
    assert (link.scheme, link.netloc, link.path) == ("https", "t.me", "/continuum_test_bot")
    assert parse_qs(link.query) == {"start": [body["code"]]}
    assert body["configured"] is True


def test_unconfigured_pair_is_explicit_and_has_no_misleading_link(api, as_member):
    body = api.post(URL, json=BODY, headers=as_member(REF)).json()
    assert body["configured"] is False
    assert body["deep_link"] is None


def test_bot_username_cannot_inject_a_url_or_query(make_client):
    import pytest
    from pydantic import ValidationError

    for value in ("bad/bot", "bad?start=leak", "@continuum_bot", "short", "x" * 33):
        with pytest.raises(ValidationError):
            make_client(TELEGRAM_BOT_USERNAME=value)


def test_a_code_can_be_consumed_only_once_across_sessions(api, as_member, db_engine):
    from app.models.telegram import TelegramInvitation
    from app.services import pairing

    code = api.post(URL, json=BODY, headers=as_member(REF)).json()["code"]
    with Session(db_engine) as session:
        invitation = pairing.consume(session, code, chat_id=123456789)
        assert invitation is not None
        assert (invitation.member_ref, invitation.contact_role) == (REF, "family_member")
    with Session(db_engine) as session:
        assert pairing.consume(session, code, chat_id=987654321) is None
        row = session.scalars(select(TelegramInvitation)).one()
        assert row.used_at is not None
        assert row.used_by_chat_id == 123456789


def test_expired_and_unknown_codes_cannot_be_consumed(api, as_member, db_engine, monkeypatch):
    from datetime import timedelta

    from app.services import pairing

    now = pairing.utcnow()
    code = api.post(URL, json=BODY, headers=as_member(REF)).json()["code"]
    monkeypatch.setattr(pairing, "utcnow", lambda: now + timedelta(days=2))
    with Session(db_engine) as session:
        assert pairing.consume(session, code, chat_id=123456789) is None
        assert pairing.consume(session, "unknown-test-code", chat_id=123456789) is None


def test_pair_replays_the_pending_invitation_without_duplicates(api, as_member, db_engine):
    first = api.post(URL, json=BODY, headers=as_member(REF)).json()
    second = api.post(URL, json=BODY, headers=as_member(REF)).json()
    assert second == first
    with db_engine.connect() as conn:
        assert len(conn.execute(select(Base.metadata.tables["telegram_invitations"])).all()) == 1


def test_database_allows_only_one_outstanding_invitation_per_member_role(api, as_member, db_engine):
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.models.telegram import TelegramInvitation

    api.post(URL, json=BODY, headers=as_member(REF))
    with Session(db_engine) as session:
        first = session.scalars(select(TelegramInvitation)).one()
        session.add(
            TelegramInvitation(
                invitation_id="0" * 26,
                member_ref=REF,
                contact_role="family_member",
                token_hash="f" * 64,
                expires_at=first.expires_at,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()


def test_expired_invitation_is_replaced_without_reviving_the_old_code(
    api, as_member, db_engine, monkeypatch
):
    from datetime import timedelta

    from app.services import pairing

    now = pairing.utcnow()
    first = api.post(URL, json=BODY, headers=as_member(REF)).json()["code"]
    monkeypatch.setattr(pairing, "utcnow", lambda: now + timedelta(days=2))
    response = api.post(URL, json=BODY, headers=as_member(REF))
    assert response.status_code == 200
    second = response.json()["code"]
    assert second != first
    with Session(db_engine) as session:
        assert pairing.consume(session, first, chat_id=123456789) is None
        assert pairing.consume(session, second, chat_id=123456789) is not None


def test_concurrent_pair_calls_return_the_same_invitation(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy import create_engine, event

    from app.services import pairing

    engine = create_engine(f"sqlite:///{tmp_path / 'pairing.sqlite'}", hide_parameters=True)
    Base.metadata.create_all(engine)
    both_inserting = Barrier(2)

    @event.listens_for(engine, "before_cursor_execute")
    def synchronize_member_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO members"):
            both_inserting.wait(timeout=10)

    def issue():
        with Session(engine) as session:
            return pairing.pair(session, REF, "test-only-secret-0123456789-abcdef", None).code

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            first, second = list(workers.map(lambda _: issue(), range(2)))
        assert first == second
        with engine.connect() as conn:
            assert (
                len(conn.execute(select(Base.metadata.tables["telegram_invitations"])).all()) == 1
            )
    finally:
        engine.dispose()


def test_pair_authentication_precedes_invalid_body_validation(api):
    assert api.post(URL, json={}).status_code == 401


def test_pairing_logs_never_contain_the_code_name_or_chat_id(api, as_member, db_engine, caplog):
    import logging

    from app.core.logging import JsonFormatter
    from app.services import pairing

    with caplog.at_level(logging.DEBUG, logger="continuum"):
        response = api.post(URL, json=BODY, headers=as_member(REF))
        code = response.json()["code"]
        with Session(db_engine) as session:
            pairing.consume(session, code, chat_id=123456789)
    logs = "\n".join(
        JsonFormatter().format(r) for r in caplog.records if r.name.startswith("continuum")
    )
    for private in (code, REF, BODY["display_name"], "123456789"):
        assert private not in logs


def test_competing_consumers_have_exactly_one_winner(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy import create_engine

    from app.services import pairing

    engine = create_engine(f"sqlite:///{tmp_path / 'consume.sqlite'}", hide_parameters=True)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        code = pairing.pair(session, REF, "test-only-secret-0123456789-abcdef", None).code
    ready = Barrier(2)

    def redeem(chat_id):
        with Session(engine) as session:
            ready.wait(timeout=10)
            return pairing.consume(session, code, chat_id) is not None

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            assert sorted(workers.map(redeem, (123456789, 987654321))) == [False, True]
    finally:
        engine.dispose()


def test_consume_without_commit_leaves_the_decision_to_the_caller(api, as_member, db_engine):
    from app.services import pairing

    code = api.post(URL, json=BODY, headers=as_member(REF)).json()["code"]
    with Session(db_engine) as session:
        assert pairing.consume(session, code, chat_id=123456789, commit=False) is not None
        session.rollback()
    with Session(db_engine) as session:
        assert pairing.consume(session, code, chat_id=987654321) is not None


def test_find_open_invitation_reads_without_consuming(api, as_member, db_engine, monkeypatch):
    from datetime import timedelta

    from app.services import pairing

    now = pairing.utcnow()
    code = api.post(URL, json=BODY, headers=as_member(REF)).json()["code"]
    with Session(db_engine) as session:
        found = pairing.find_open_invitation(session, code)
        assert found is not None and found.member_ref == REF
        assert pairing.find_open_invitation(session, code) is not None
        assert pairing.find_open_invitation(session, "unknown-test-code") is None
        pairing.consume(session, code, chat_id=123456789)
        assert pairing.find_open_invitation(session, code) is None
    monkeypatch.setattr(pairing, "utcnow", lambda: now + timedelta(days=2))
    with Session(db_engine) as session:
        assert pairing.find_open_invitation(session, code) is None
