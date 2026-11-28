"""Alan Continuum API: application factory. Run with `uvicorn app.main:app`."""

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.controllers import api_router
from app.core.config import Settings
from app.core.database import Database
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware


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
    if settings.auto_create_schema and app.state.database.configured:
        app.state.database.create_all()
    # Built on first use (see dependencies.get_voice_turn): it holds the conversation state.
    app.state.voice_turn = None
    app.state.voice_turn_lock = threading.Lock()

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
    return app


app = create_app()
