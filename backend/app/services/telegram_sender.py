"""Outbound Telegram messages behind one small interface.

The webhook builds a reply on every branch and hands it to a `TelegramSender`. A failed or
skipped send never raises: the caller gets `False` and Telegram still gets its 200, otherwise
it would redeliver the same update forever. Neither implementation logs a chat id, a message
text or a token.
"""

import json
import logging
import urllib.request
from typing import Protocol

log = logging.getLogger("continuum.telegram")


class TelegramSender(Protocol):
    def send_message(self, chat_id: int, text: str) -> bool:
        """True when the message was handed to Telegram. Never raises."""
        ...


class DryRunSender:
    """The default: records that a send would have happened, and nothing else."""

    def send_message(self, chat_id: int, text: str) -> bool:
        log.info("telegram send skipped: dry_run")
        return True


class LiveSender:
    """Calls Telegram's sendMessage with the standard library (no HTTP client dependency).

    Used only when TELEGRAM_DISPATCH=live. The bot token sits in the request URL, so neither
    the URL nor any exception message is ever logged: a failure is reported by its type.
    """

    def __init__(self, token: str, timeout: float = 5.0) -> None:
        self._token = token
        self._timeout = timeout

    def send_message(self, chat_id: int, text: str) -> bool:
        body = json.dumps({"chat_id": chat_id, "text": text}).encode()
        try:
            # The https scheme is fixed in the literal: the token is the only variable part.
            with urllib.request.urlopen(
                urllib.request.Request(
                    f"https://api.telegram.org/bot{self._token}/sendMessage",
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                ),
                timeout=self._timeout,
            ) as response:
                answer = json.loads(response.read())
        except (OSError, ValueError) as exc:
            # URLError, HTTPError and timeouts are all OSError; bad JSON is a ValueError.
            log.warning("telegram send failed", extra={"error": type(exc).__name__})
            return False
        if not isinstance(answer, dict) or answer.get("ok") is not True:
            log.warning("telegram send refused", extra={"error": "not_ok"})
            return False
        return True
