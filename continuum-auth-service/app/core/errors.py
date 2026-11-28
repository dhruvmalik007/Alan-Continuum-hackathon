"""Application errors and their JSON representation."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    status_code = 500

    def __init__(
        self, detail: str, *, reason: str | None = None, **extra: object
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.reason = reason
        self.extra = extra


class UnauthorizedError(AppError):
    status_code = 401


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class VersionConflictError(ConflictError):
    def __init__(self, current_version: int) -> None:
        super().__init__(
            "State version conflict",
            reason="version_conflict",
            current_version=current_version,
        )


class MemberRefConflictError(ConflictError):
    def __init__(self, member_ref: str) -> None:
        super().__init__(
            "This member reference is already linked to another account",
            reason="member_ref_conflict",
        )


class ServiceUnavailableError(AppError):
    status_code = 503


async def _app_error(_: Request, exc: AppError) -> JSONResponse:
    body: dict[str, object] = {"detail": exc.detail}
    if exc.reason:
        body["reason"] = exc.reason
    body.update(exc.extra)
    return JSONResponse(body, status_code=exc.status_code)


async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {key: error[key] for key in ("type", "loc", "msg") if key in error}
        for error in exc.errors()
    ]
    return JSONResponse({"detail": errors}, status_code=422)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
