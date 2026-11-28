from typing import Any

from pydantic import BaseModel


class ErrorView(BaseModel):
    """Documents the envelope built by `core/errors.py`."""

    detail: str
    reason: str
    hint: str | None = None
    request_id: str


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """The `responses=` entry of a route, so that OpenAPI shows the envelope."""
    return {code: {"model": ErrorView} for code in status_codes}
