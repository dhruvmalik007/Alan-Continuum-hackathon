"""Alan Continuum API: application factory. Run with `uvicorn app.main:app`."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.controllers import api_router
from app.core.config import Settings
from app.core.database import Database
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware

log = logging.getLogger("continuum")
AI_MODEL = os.environ.get("HACKATHON_AI_MODEL", "claude-sonnet")
ai_router = APIRouter()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    app.state.database.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="Alan Continuum API",
        lifespan=lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )
    app.state.settings = settings
    url = settings.database_url.get_secret_value() if settings.database_url else None
    app.state.database = Database(url)

    # The last middleware added is the outermost: CORS must also cover error responses.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    register_error_handlers(app)
    app.include_router(api_router)
    app.include_router(ai_router)
    return app


class ChatRequest(BaseModel):
    message: str
    max_tokens: int = 1024


@ai_router.get("/v1/ai/health")
def ai_health() -> dict:
    return {
        "configured": bool(
            os.environ.get("HACKATHON_AI_BASE_URL") and os.environ.get("HACKATHON_AI_KEY")
        ),
        "model": AI_MODEL,
    }


@ai_router.post("/v1/ai/chat")
def ai_chat(request: ChatRequest) -> dict:
    base_url = os.environ.get("HACKATHON_AI_BASE_URL", "")
    api_key = os.environ.get("HACKATHON_AI_KEY", "")
    if not base_url or not api_key:
        raise HTTPException(
            status_code=503,
            detail="HACKATHON_AI_BASE_URL and HACKATHON_AI_KEY must be set",
        )
    try:
        import anthropic

        client = anthropic.Anthropic(base_url=base_url, api_key=api_key)
        message = client.messages.create(
            model=AI_MODEL,
            max_tokens=request.max_tokens,
            messages=[{"role": "user", "content": request.message}],
        )
        reply = "".join(
            block.text for block in message.content if getattr(block, "type", None) == "text"
        )
    except Exception as exc:
        log.warning("claude gateway call failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail=f"Claude gateway call failed: {type(exc).__name__}",
        ) from exc
    return {"reply": reply, "model": AI_MODEL}


app = create_app()
