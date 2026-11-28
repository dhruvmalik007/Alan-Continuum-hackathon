"""One JSON object per line on stdout, for the app and for uvicorn.

Health data must not end up in logs: exceptions are logged as their type and stack
frames, never their message, and request bodies and query strings are never logged.
"""

import json
import logging
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from types import TracebackType

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

EXTRA_FIELDS = ("method", "route", "status", "duration_ms", "error", "stack")


def safe_stack(tb: TracebackType | None) -> str:
    """File, line number and function of each frame. No source text, no values."""
    frames = traceback.extract_tb(tb)
    return " <- ".join(f"{f.filename}:{f.lineno} in {f.name}" for f in reversed(frames))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if request_id := request_id_var.get():
            entry["request_id"] = request_id
        entry.update({key: record.__dict__[key] for key in EXTRA_FIELDS if key in record.__dict__})
        if record.exc_info and record.exc_info[0]:
            entry["error"] = record.exc_info[0].__name__
            entry["stack"] = safe_stack(record.exc_info[2])
        return json.dumps(entry, ensure_ascii=False)


class _JsonHandler(logging.StreamHandler):
    """Marker class, so that reconfiguring replaces only our own handler."""


def configure_logging(level: str) -> None:
    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if not isinstance(h, _JsonHandler)]
    handler = _JsonHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)

    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # Replaced by RequestContextMiddleware: uvicorn's access log includes query strings.
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False
    logging.getLogger("httpx").setLevel(logging.WARNING)
