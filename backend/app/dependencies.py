"""FastAPI dependencies. Controllers receive what they need from here, never from globals."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Database
from app.core.errors import ServiceUnavailableError
from app.services.voice_turn import VoiceTurnService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_session(database: Annotated[Database, Depends(get_database)]) -> Iterator[Session]:
    """One session per request. Services commit explicitly; anything else is rolled back."""
    if not database.configured:
        raise ServiceUnavailableError("Database is not configured")
    with database.session() as session:
        yield session


def get_voice_turn(request: Request) -> VoiceTurnService:
    """One service per process: it keeps pending clarifications and the dedupe ledger."""
    state = request.app.state
    with state.voice_turn_lock:
        if state.voice_turn is None:
            state.voice_turn = VoiceTurnService(state.settings)
    return state.voice_turn


SettingsDep = Annotated[Settings, Depends(get_settings)]
VoiceTurnDep = Annotated[VoiceTurnService, Depends(get_voice_turn)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SessionDep = Annotated[Session, Depends(get_session)]
