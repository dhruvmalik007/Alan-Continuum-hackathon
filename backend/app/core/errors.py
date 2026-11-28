"""Application errors and their HTTP representation.

Every error has the same envelope: `{detail, reason, hint?, request_id}`. The app
shows `detail` and `hint` to the patient, so both are fixed French copy: no internals,
submitted values or upstream messages.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.core.logging import request_id_var

log = logging.getLogger("continuum.errors")


class AppError(Exception):
    """Raised by services and dependencies. `reason` is the stable machine code."""

    status_code = 500
    reason = "internal_error"
    headers: dict[str, str] | None = None

    def __init__(self, detail: str, *, reason: str | None = None, hint: str | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.hint = hint
        if reason:
            self.reason = reason


class UnauthorizedError(AppError):
    status_code = 401
    reason = "invalid_token"
    headers = {"WWW-Authenticate": "Bearer"}


class ForbiddenError(AppError):
    status_code = 403
    reason = "forbidden"


class NotFoundError(AppError):
    status_code = 404
    reason = "not_found"


class ConflictError(AppError):
    status_code = 409
    reason = "conflict"


class ServiceUnavailableError(AppError):
    status_code = 503
    reason = "not_configured"


def error_response(
    status_code: int,
    detail: str,
    reason: str,
    hint: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = {"detail": detail, "reason": reason, "request_id": request_id_var.get() or ""}
    if hint:
        body["hint"] = hint
    return JSONResponse(body, status_code=status_code, headers=headers)


class UnauthorizedError(AppError):
    status_code = 401


async def _app_error(_: Request, exc: AppError) -> JSONResponse:
    return error_response(exc.status_code, exc.detail, exc.reason, exc.hint, exc.headers)


async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Submitted values may be health data: they are never echoed.
    errors = exc.errors()
    if any(e["type"] == "json_invalid" for e in errors):
        return error_response(400, "Requête illisible.", "malformed_request")
    # An unknown key is client-supplied text, so only declared field names are listed.
    fields = {
        ".".join(str(part) for part in e["loc"][1:])
        for e in errors
        if e["type"] != "extra_forbidden"
    }
    hints = []
    if fields - {""}:
        hints.append("À vérifier : " + ", ".join(sorted(fields - {""})))
    if any(e["type"] == "extra_forbidden" for e in errors):
        hints.append("Retirez les champs inconnus.")
    return error_response(422, "Données invalides.", "invalid_payload", " ".join(hints) or None)


async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
    """Errors raised by the framework itself, such as an unknown route."""
    detail, reason = {
        400: ("Requête illisible.", "malformed_request"),
        404: ("Ressource introuvable.", "not_found"),
        405: ("Méthode non autorisée.", "method_not_allowed"),
    }.get(exc.status_code, ("Requête refusée.", "http_error"))
    return error_response(exc.status_code, detail, reason, headers=exc.headers)


async def _database_error(_: Request, exc: Exception) -> JSONResponse:
    log.error("database unavailable", extra={"error": type(exc).__name__})
    return error_response(
        503, "Service momentanément indisponible.", "database_unavailable", "Réessayez."
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(HTTPException, _http_error)
    for exc_class in (OperationalError, InterfaceError, PoolTimeoutError):
        app.add_exception_handler(exc_class, _database_error)
