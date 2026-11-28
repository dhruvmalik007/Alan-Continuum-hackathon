"""PostgreSQL/SQLite access for the auth service."""

import logging
import threading

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

log = logging.getLogger("continuum.auth.db")


def normalize_url(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


class Database:
    def __init__(self, url: str | None) -> None:
        self._url = normalize_url(url) if url else None
        self._engine: Engine | None = None
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return self._url is not None

    @property
    def engine(self) -> Engine:
        if self._url is None:
            raise RuntimeError("DATABASE_URL is not set")
        with self._lock:
            if self._engine is None:
                if self._url.startswith("sqlite"):
                    self._engine = create_engine(
                        self._url,
                        connect_args={"check_same_thread": False},
                        poolclass=StaticPool,
                        hide_parameters=True,
                    )
                else:
                    self._engine = create_engine(
                        self._url,
                        pool_pre_ping=True,
                        pool_size=5,
                        max_overflow=5,
                        pool_timeout=3,
                        pool_recycle=1800,
                        hide_parameters=True,
                        connect_args={"connect_timeout": 3},
                    )
        return self._engine

    def session(self) -> Session:
        return Session(self.engine, expire_on_commit=False)

    def create_all(self) -> None:
        from app.models import Base

        Base.metadata.create_all(self.engine)

    def ping(self) -> bool:
        if not self.configured:
            return False
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception as exc:
            log.warning("db check failed: %s", type(exc).__name__)
            return False

    def dispose(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
