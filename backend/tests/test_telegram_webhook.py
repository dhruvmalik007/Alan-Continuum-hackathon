"""POST /telegram/webhook: the secret gate, replay guard and one reply per branch.

Every payload is made up. The sender is a fake: no test touches the network.
"""

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dependencies import get_session, get_telegram_sender
from app.models.telegram import TelegramUpdate

URL = "/telegram/webhook"
SECRET = "test-only-webhook-secret"
HEADER = "X-Telegram-Bot-Api-Secret-Token"
CHAT_ID = 424242001


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    def send_message(self, chat_id: int, text: str) -> bool:
        self.sent.append((chat_id, text))
        return True


class Hook:
    def __init__(self, client, sender: FakeSender, engine) -> None:
        self.client, self.sender, self.engine = client, sender, engine

    def post(self, update: dict, secret: str | None = SECRET):
        headers = {} if secret is None else {HEADER: secret}
        return self.client.post(URL, json=update, headers=headers)

    def count(self, model) -> int:
        with Session(self.engine) as session:
            return session.scalar(select(func.count()).select_from(model))


def message(update_id: int, text: str, chat_type: str = "private", chat_id: int = CHAT_ID):
    return {
        "update_id": update_id,
        "message": {"message_id": 1, "chat": {"id": chat_id, "type": chat_type}, "text": text},
    }


@pytest.fixture
def hook(make_client, db_engine):
    client = make_client(TELEGRAM_WEBHOOK_SECRET=SECRET)
    sender = FakeSender()

    def session():
        with Session(db_engine, expire_on_commit=False) as s:
            yield s

    client.app.dependency_overrides[get_session] = session
    client.app.dependency_overrides[get_telegram_sender] = lambda: sender
    return Hook(client, sender, db_engine)


def test_a_wrong_secret_is_rejected_without_side_effects(hook):
    response = hook.post(message(1, "/aide"), secret="not-the-secret")
    assert response.status_code == 403
    assert hook.sender.sent == []
    assert hook.count(TelegramUpdate) == 0


def test_a_missing_secret_header_is_rejected_without_side_effects(hook):
    response = hook.post(message(1, "/aide"), secret=None)
    assert response.status_code == 403
    assert hook.sender.sent == []
    assert hook.count(TelegramUpdate) == 0


def test_the_webhook_fails_closed_when_the_server_has_no_secret(make_client, db_engine):
    client = make_client()
    sender = FakeSender()
    client.app.dependency_overrides[get_telegram_sender] = lambda: sender
    for header in ({}, {HEADER: ""}, {HEADER: SECRET}):
        response = client.post(URL, json=message(1, "/aide"), headers=header)
        assert response.status_code == 403
    assert sender.sent == []


def test_the_secret_is_checked_before_the_body_is_read(hook):
    response = hook.client.post(URL, content=b"not json", headers={HEADER: "wrong"})
    assert response.status_code == 403


def test_a_valid_secret_is_acknowledged_with_ok_true(hook):
    response = hook.post({"update_id": 7, "edited_message": {"message_id": 1}})
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_an_unreadable_body_with_a_valid_secret_is_acknowledged_and_ignored(hook):
    response = hook.client.post(URL, content=b"not json", headers={HEADER: SECRET})
    assert response.json() == {"ok": True}
    assert hook.sender.sent == []


def test_dispatch_defaults_to_dry_run_and_live_needs_a_bot_token(make_client):
    from app.core.config import Settings
    from app.services.telegram_sender import DryRunSender

    assert Settings().telegram_dispatch == "dry_run"
    client = make_client()
    assert isinstance(get_telegram_sender(client.app.state.settings), DryRunSender)
    with pytest.raises(ValidationError):
        make_client(TELEGRAM_DISPATCH="loud")
    with pytest.raises(ValidationError):
        make_client(TELEGRAM_DISPATCH="live")


def test_dry_run_sender_sends_nothing_and_does_not_log_the_text(caplog):
    import logging

    from app.services.telegram_sender import DryRunSender

    with caplog.at_level(logging.DEBUG, logger="continuum"):
        assert DryRunSender().send_message(CHAT_ID, "texte confidentiel fictif") is True
    logs = " ".join(r.getMessage() for r in caplog.records)
    assert "dry_run" in logs
    assert "confidentiel" not in logs
    assert str(CHAT_ID) not in logs


def test_the_same_update_id_is_processed_once(hook):
    update = message(5, "/aide")
    assert hook.post(update).json() == {"ok": True}
    assert hook.post(update).json() == {"ok": True}
    assert len(hook.sender.sent) == 1
    assert hook.count(TelegramUpdate) == 1


def test_the_update_ledger_keeps_a_hash_and_never_the_text(hook, db_engine):
    import hashlib
    import json

    update = message(6, "texte libre fictif")
    hook.client.post(URL, content=json.dumps(update), headers={HEADER: SECRET})
    with Session(db_engine) as session:
        row = session.scalars(select(TelegramUpdate)).one()
    assert row.update_id == 6
    assert row.payload_hash == hashlib.sha256(json.dumps(update).encode()).hexdigest()
    assert row.status == "processed"
    assert row.processed_at is not None
    assert "libre" not in repr(row.__dict__)


def test_an_update_that_failed_midway_is_not_ignored_when_telegram_resends_it(hook, monkeypatch):
    from app.services import telegram_webhook

    real = telegram_webhook.reply_for
    calls = []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("simulated crash after the replay guard was written")
        return real(*args, **kwargs)

    monkeypatch.setattr(telegram_webhook, "reply_for", flaky)
    first = hook.post(message(8, "/aide"))
    assert first.status_code == 500
    assert hook.count(TelegramUpdate) == 0
    assert hook.sender.sent == []
    second = hook.post(message(8, "/aide"))
    assert second.json() == {"ok": True}
    assert len(hook.sender.sent) == 1
    assert hook.count(TelegramUpdate) == 1


def test_a_failed_send_is_acknowledged_and_recorded_by_status(hook, db_engine):
    hook.sender.send_message = lambda chat_id, text: False
    assert hook.post(message(9, "/aide")).json() == {"ok": True}
    with Session(db_engine) as session:
        assert session.scalars(select(TelegramUpdate)).one().status == "send_failed"
    # The update is settled: a redelivery does not try again.
    assert hook.post(message(9, "/aide")).json() == {"ok": True}
