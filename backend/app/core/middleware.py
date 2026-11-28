"""Request id, access log and last-resort error handling, as a plain ASGI middleware."""

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import request_id_var, safe_stack

log = logging.getLogger("continuum.request")

SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get("x-request-id", "")
        request_id = incoming if SAFE_REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status, response_started = message["status"], True
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception as exc:
            # Type and frames only: an exception message can quote user data.
            log.error(
                "unhandled error",
                extra={"error": type(exc).__name__, "stack": safe_stack(exc.__traceback__)},
            )
            if response_started:
                raise RuntimeError("response interrupted") from None
            response = JSONResponse({"detail": "Internal server error"}, status_code=500)
            await response(scope, receive, send_with_request_id)
        finally:
            self._log_request(scope, status, started)
            request_id_var.reset(token)

    @staticmethod
    def _log_request(scope: Scope, status: int, started: float) -> None:
        # The route template, not the raw path: identifiers in URLs stay out of the logs.
        route = getattr(scope.get("route"), "path", None) or "other"
        # Probes hit /health every few seconds; successful ones are only logged in DEBUG.
        quiet = route.startswith("/health") and status < 400
        log.log(
            logging.DEBUG if quiet else logging.INFO,
            "request",
            extra={
                "method": scope["method"],
                "route": route,
                "status": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
