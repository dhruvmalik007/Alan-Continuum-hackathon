from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Database
from app.core.errors import ServiceUnavailableError, UnauthorizedError
from app.core.security import AuthError, Claims, TokenVerifier

bearer = HTTPBearer(auto_error=False)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_verifier(request: Request) -> TokenVerifier:
    return request.app.state.verifier


def get_session(
    database: Annotated[Database, Depends(get_database)],
) -> Iterator[Session]:
    if not database.configured:
        raise ServiceUnavailableError("Database is not configured")
    with database.session() as session:
        yield session


def get_claims(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    verifier: Annotated[TokenVerifier, Depends(get_verifier)],
) -> Claims:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication required")
    try:
        return verifier.verify(credentials.credentials)
    except AuthError as exc:
        raise UnauthorizedError(str(exc) or "Invalid token") from exc


SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SessionDep = Annotated[Session, Depends(get_session)]
ClaimsDep = Annotated[Claims, Depends(get_claims)]
VerifierDep = Annotated[TokenVerifier, Depends(get_verifier)]
