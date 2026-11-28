from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import VersionConflictError
from app.core.security import Claims
from app.models import AppState
from app.models.base import utcnow
from app.services.session import SessionService


class StateService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._sessions = SessionService(db)

    def get(self, claims: Claims) -> AppState:
        return self._sessions.get(claims).state

    def update(self, claims: Claims, data: dict[str, Any], version: int) -> AppState:
        state = self._sessions.get(claims).state
        if state.version != version:
            raise VersionConflictError(state.version)
        state.data = data
        state.version += 1
        state.updated_at = utcnow()
        self._db.commit()
        return state
