"""FastAPI dependencies. Controllers receive what they need from here, never from globals."""

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Database
from app.core.errors import (
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from app.services import tokens
from app.services.audio_turn import AudioTurnService
from app.services.speech import SpeechClient
from app.services.telegram_sender import DryRunSender, LiveSender, TelegramSender
from app.services.voice_turn import VoiceTurnService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_session(database: Annotated[Database, Depends(get_database)]) -> Iterator[Session]:
    """One session per request. Services commit explicitly; anything else is rolled back."""
    if not database.configured:
        raise ServiceUnavailableError("Service non configuré.")
    with database.session() as session:
        yield session


def get_voice_turn(request: Request) -> VoiceTurnService:
    """One service per process: it keeps pending clarifications and the dedupe ledger."""
    state = request.app.state
    with state.voice_turn_lock:
        if state.voice_turn is None:
            state.voice_turn = VoiceTurnService(state.settings)
    return state.voice_turn


def get_speech(request: Request) -> SpeechClient:
    """The speech worker. Unset means the audio route does not work, not that it guesses."""
    url = request.app.state.settings.voice_service_url
    if url is None:
        raise ServiceUnavailableError("Service vocal non configuré.")
    return SpeechClient(url)


def get_audio_turn(
    turn: Annotated[VoiceTurnService, Depends(get_voice_turn)],
    speech: Annotated[SpeechClient, Depends(get_speech)],
) -> AudioTurnService:
    return AudioTurnService(turn, speech)


SettingsDep = Annotated[Settings, Depends(get_settings)]
VoiceTurnDep = Annotated[VoiceTurnService, Depends(get_voice_turn)]
AudioTurnDep = Annotated[AudioTurnService, Depends(get_audio_turn)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SessionDep = Annotated[Session, Depends(get_session)]


def get_telegram_sender(settings: SettingsDep) -> TelegramSender:
    """Replies are only really sent when TELEGRAM_DISPATCH=live was set on purpose."""
    # Settings already refuse "live" without a token, so a sender is never built without one.
    if settings.telegram_dispatch == "live" and settings.telegram_bot_token:
        return LiveSender(settings.telegram_bot_token.get_secret_value())
    return DryRunSender()


TelegramSenderDep = Annotated[TelegramSender, Depends(get_telegram_sender)]


bearer_scheme = HTTPBearer(auto_error=False)


def require_dev_auth(settings: SettingsDep) -> None:
    """A disabled dev route does not exist."""
    if not settings.dev_auth_enabled:
        raise NotFoundError("Ressource introuvable.")


def require_authenticated_member(
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> str:
    """Authenticate before parsing member-specific request data."""
    subject = None
    # Turning dev auth off also revokes the tokens it issued.
    if credentials and settings.dev_auth_enabled:
        secret = settings.dev_auth_secret.get_secret_value()
        subject = tokens.subject(credentials.credentials, secret)
    if subject is None:
        raise UnauthorizedError("Session expirée ou invalide.", hint="Reconnectez-vous.")
    return subject


AuthenticatedMember = Annotated[str, Depends(require_authenticated_member)]


def require_member(ref: str, subject: AuthenticatedMember) -> str:
    """The `{ref}` of the path, once the bearer proves the caller is that member."""
    if subject != ref:
        raise ForbiddenError("Accès refusé.", reason="wrong_subject")
    return subject


MemberRef = Annotated[str, Depends(require_member)]


def get_voice_database_session(database: DatabaseDep) -> Iterator[Session | None]:
    if not database.configured:
        yield None
        return
    with database.session() as session:
        yield session


VoiceDatabaseSession = Annotated[Session | None, Depends(get_voice_database_session)]


def require_webhook_secret(
    settings: SettingsDep,
    secret: Annotated[str | None, Header(alias="X-Telegram-Bot-Api-Secret-Token")] = None,
) -> None:
    """Runs before the body is read or the database is opened. Without a configured secret
    every call is refused: an unset variable must never mean an open webhook."""
    expected = settings.telegram_webhook_secret
    if expected is None or not expected.get_secret_value() or not secret:
        raise ForbiddenError("Accès refusé.", reason="invalid_webhook_secret")
    # Constant time, on bytes: compare_digest rejects non-ASCII str.
    if not hmac.compare_digest(secret.encode(), expected.get_secret_value().encode()):
        raise ForbiddenError("Accès refusé.", reason="invalid_webhook_secret")


async def read_raw_body(request: Request) -> bytes:
    """The payload hash is taken over the exact bytes Telegram sent."""
    return await request.body()


RawBody = Annotated[bytes, Depends(read_raw_body)]


def require_internal_service(
    settings: SettingsDep,
    token: Annotated[str | None, Header(alias="X-Internal-Api-Token")] = None,
) -> None:
    secret = settings.internal_api_token
    if (
        secret is None
        or token is None
        or not hmac.compare_digest(token.encode(), secret.get_secret_value().encode())
    ):
        raise UnauthorizedError("Accès de service refusé.")


InternalService = Annotated[None, Depends(require_internal_service)]
