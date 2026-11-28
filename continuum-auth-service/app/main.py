from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.controllers import api_router
from app.core.config import Settings
from app.core.database import Database
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.security import TokenVerifier, build_verifier


def create_app(
    settings: Settings | None = None,
    verifier: TokenVerifier | None = None,
) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    database = Database(
        settings.database_url.get_secret_value() if settings.database_url else None
    )
    if settings.auto_create_schema:
        database.create_all()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        database.dispose()

    app = FastAPI(
        title="Continuum Auth Service",
        version="0.1.0",
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.database = database
    app.state.verifier = verifier or build_verifier(settings)

    origins = settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )

    register_error_handlers(app)
    app.include_router(api_router)
    return app
