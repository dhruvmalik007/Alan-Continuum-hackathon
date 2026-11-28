"""Outbound Telegram messages behind one small interface.

The webhook builds a reply on every branch and hands it to a `TelegramSender`. A failed or
skipped send never raises: the caller gets `False` and Telegram still gets its 200, otherwise
it would redeliver the same update forever. Neither implementation logs a chat id, a message
text or a token.
"""

import logging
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
