"""The live sender is only ever exercised against a simulated urllib: no network, no token."""

import json
import logging
import urllib.error
import urllib.request

import pytest

from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.dependencies import get_telegram_sender
from app.services.telegram_sender import DryRunSender, LiveSender

TOKEN = "123456:fake-bot-token-for-tests-only"
CHAT_ID = 424242001


class FakeResponse:
    def __init__(self, body: bytes = b'{"ok": true}') -> None:
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def urlopen(monkeypatch):
    calls = []

    def fake(request, timeout=None):
        calls.append((request, timeout))
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return calls


def test_live_sender_posts_to_the_send_message_endpoint_with_a_timeout(urlopen):
    assert LiveSender(TOKEN).send_message(CHAT_ID, "Bonjour fictif") is True
    ((request, timeout),) = urlopen
    assert request.full_url == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert request.get_method() == "POST"
    assert json.loads(request.data) == {"chat_id": CHAT_ID, "text": "Bonjour fictif"}
    assert request.get_header("Content-type") == "application/json"
    assert timeout is not None and 0 < timeout <= 10


@pytest.mark.parametrize(
    "failure",
    [
        urllib.error.URLError("refused " + TOKEN),
        urllib.error.HTTPError(f"https://x/bot{TOKEN}/", 401, "Unauthorized", {}, None),
        TimeoutError("timed out " + TOKEN),
        OSError("reset " + TOKEN),
    ],
)
def test_a_failed_send_returns_false_without_raising_or_logging_secrets(
    monkeypatch, caplog, failure
):
    def boom(request, timeout=None):
        raise failure

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with caplog.at_level(logging.DEBUG):
        assert LiveSender(TOKEN).send_message(CHAT_ID, "texte fictif") is False
    logs = "\n".join(JsonFormatter().format(r) for r in caplog.records)
    assert type(failure).__name__ in logs
    for private in (TOKEN, str(CHAT_ID), "texte fictif", "api.telegram.org"):
        assert private not in logs


@pytest.mark.parametrize("body", [b'{"ok": false}', b"not json", b"[]"])
def test_a_refusal_or_unreadable_answer_from_telegram_is_a_failed_send(monkeypatch, body):
    monkeypatch.setattr(urllib.request, "urlopen", lambda r, timeout=None: FakeResponse(body))
    assert LiveSender(TOKEN).send_message(CHAT_ID, "texte fictif") is False


def test_live_dispatch_must_be_chosen_explicitly(monkeypatch):
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_DISPATCH"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    assert isinstance(get_telegram_sender(Settings()), DryRunSender)
    monkeypatch.setenv("TELEGRAM_DISPATCH", "dry_run")
    assert isinstance(get_telegram_sender(Settings()), DryRunSender)
    monkeypatch.setenv("TELEGRAM_DISPATCH", "live")
    assert isinstance(get_telegram_sender(Settings()), LiveSender)


def test_the_settings_do_not_print_the_bot_token(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "webhook-secret-for-tests")
    shown = repr(Settings())
    assert TOKEN not in shown and "webhook-secret-for-tests" not in shown
