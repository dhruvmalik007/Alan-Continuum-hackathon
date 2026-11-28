"""Application errors and their HTTP representation."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Raised by services; `detail` is sent to the client, so keep it free of internals."""

    status_code = 500

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class ServiceUnavailableError(AppError):
    status_code = 503


class UnauthorizedError(AppError):
    status_code = 401


async def _app_error(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default echoes the submitted values back; they may be health data.
    errors = [{key: e[key] for key in ("type", "loc", "msg") if key in e} for e in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
