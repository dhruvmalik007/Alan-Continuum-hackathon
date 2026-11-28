from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import MemberRefConflictError, NotFoundError, UnauthorizedError
from app.core.security import Claims
from app.models import AppState, User, UserSession
from app.models.base import utcnow


@dataclass
class SessionBundle:
    user: User
    session: UserSession
    state: AppState


class SessionService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def _user(self, claims: Claims) -> User | None:
        return self._db.scalar(select(User).where(User.cognito_sub == claims.sub))

    def _state(self, user_id: str) -> AppState | None:
        return self._db.get(AppState, user_id)

    def _session(self, user_id: str) -> UserSession | None:
        return self._db.scalar(
            select(UserSession).where(UserSession.user_id == user_id)
        )

    def _claim_member_ref(self, user: User, member_ref: str | None) -> None:
        if member_ref is None:
            return
        if user.member_ref is not None and user.member_ref != member_ref:
            raise MemberRefConflictError(member_ref)
        if user.member_ref == member_ref:
            return
        other = self._db.scalar(select(User).where(User.member_ref == member_ref))
        if other is not None and other.id != user.id:
            raise MemberRefConflictError(member_ref)
        user.member_ref = member_ref

    def sync(
        self, claims: Claims, member_ref: str | None, display_name: str | None
    ) -> SessionBundle:
        user = self._user(claims)
        now = utcnow()

        if user is None:
            if member_ref is not None:
                existing = self._db.scalar(
                    select(User).where(User.member_ref == member_ref)
                )
                if existing is not None:
                    raise MemberRefConflictError(member_ref)
            user = User(
                cognito_sub=claims.sub,
                email=claims.email,
                member_ref=member_ref,
                display_name=display_name or claims.name,
                last_seen_at=now,
            )
            self._db.add(user)
            self._db.flush()
        else:
            user.email = claims.email
            if display_name:
                user.display_name = display_name
            elif not user.display_name:
                user.display_name = claims.name
            self._claim_member_ref(user, member_ref)
            user.last_seen_at = now

        session = self._session(user.id)
        if session is None:
            session = UserSession(user_id=user.id, created_at=now, last_seen_at=now)
            self._db.add(session)
        else:
            session.last_seen_at = now
            session.revoked_at = None

        state = self._state(user.id)
        if state is None:
            state = AppState(user_id=user.id, data={}, version=1, updated_at=now)
            self._db.add(state)

        self._db.commit()
        return SessionBundle(user=user, session=session, state=state)

    def get(self, claims: Claims) -> SessionBundle:
        user = self._user(claims)
        if user is None:
            raise NotFoundError("Session not found")
        session = self._session(user.id)
        if session is None or session.revoked_at is not None:
            raise UnauthorizedError("Session revoked")
        state = self._state(user.id)
        if state is None:
            state = AppState(user_id=user.id, data={}, version=1)
            self._db.add(state)
            self._db.commit()
        return SessionBundle(user=user, session=session, state=state)

    def revoke(self, claims: Claims) -> None:
        user = self._user(claims)
        if user is None:
            raise NotFoundError("Session not found")
        session = self._session(user.id)
        if session is None:
            raise NotFoundError("Session not found")
        session.revoked_at = utcnow()
        self._db.commit()
