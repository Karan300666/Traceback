import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import create_access_token, hash_token
from app.db.models import AuthSession, RefreshToken, User
from app.services.revocation import revoke_access

log = structlog.get_logger()


class InvalidRefreshToken(Exception):
    pass


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    expires_in: int
    refresh_token: str | None
    refresh_expires_in: int | None


def _refresh_ttl() -> timedelta:
    return timedelta(days=get_settings().refresh_token_ttl_days)


def _deadline(created_at: datetime) -> datetime:
    """A session ends this long after login, however often it is refreshed."""
    return created_at + timedelta(days=get_settings().session_max_days)


def _add_refresh_token(
    db: AsyncSession, session_id: uuid.UUID, now: datetime, deadline: datetime
) -> tuple[str, int]:
    raw = secrets.token_urlsafe(48)
    expires_at = min(now + _refresh_ttl(), deadline)
    db.add(RefreshToken(session_id=session_id, token_hash=hash_token(raw), expires_at=expires_at))
    return raw, max(1, int((expires_at - now).total_seconds()))


async def start_session(db: AsyncSession, user: User) -> IssuedTokens:
    now = datetime.now(UTC)
    auth_session = AuthSession(id=uuid.uuid4(), user_id=user.id, created_at=now)
    db.add(auth_session)
    await db.flush()

    raw, refresh_in = _add_refresh_token(db, auth_session.id, now, _deadline(now))
    await db.commit()

    access, expires_in = create_access_token(user.id, auth_session.id)
    return IssuedTokens(access, expires_in, raw, refresh_in)


async def _find_token(db: AsyncSession, raw: str) -> RefreshToken | None:
    result = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    return result.scalar_one_or_none()


async def refresh(db: AsyncSession, raw: str) -> IssuedTokens:
    now = datetime.now(UTC)

    row = await _find_token(db, raw)
    if row is None:
        raise InvalidRefreshToken
    auth_session = await db.get(AuthSession, row.session_id)
    if auth_session is None or auth_session.revoked_at is not None or row.expires_at <= now:
        raise InvalidRefreshToken

    deadline = _deadline(auth_session.created_at)
    if now >= deadline:
        await _revoke_session(db, auth_session.id)
        log.info("session_max_age_reached")
        raise InvalidRefreshToken

    user = await db.get(User, auth_session.user_id)
    if user is None:
        raise InvalidRefreshToken

    # Claim this token. Only one request can set replaced_at on a fresh token.
    claimed = cast(
        "CursorResult[Any]",
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.id == row.id, RefreshToken.replaced_at.is_(None))
            .values(replaced_at=now)
        ),
    )
    if claimed.rowcount == 1:
        new_raw, refresh_in = _add_refresh_token(db, row.session_id, now, deadline)
        await db.commit()
        access, expires_in = create_access_token(user.id, row.session_id)
        return IssuedTokens(access, expires_in, new_raw, refresh_in)

    # Already replaced. A request racing with the first one is fine.
    await db.refresh(row)
    grace = timedelta(seconds=get_settings().refresh_grace_seconds)
    if row.replaced_at is not None and now - row.replaced_at <= grace:
        access, expires_in = create_access_token(user.id, row.session_id)
        return IssuedTokens(access, expires_in, None, None)

    # An old token came back after the grace window: treat it as stolen. Whoever holds the
    # newer token (the attacker or the user) is logged out too; the user signs in again.
    await _revoke_session(db, auth_session.id)
    log.warning("refresh_token_reuse_detected")
    raise InvalidRefreshToken


async def _revoke_session(db: AsyncSession, session_id: uuid.UUID) -> None:
    """End a session: its refresh tokens stop working, and its access tokens are denied at once."""
    await db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await db.commit()
    await revoke_access([session_id])


async def revoke_all_sessions(
    db: AsyncSession, user_id: uuid.UUID, *, keep: uuid.UUID | None = None
) -> None:
    """End every session of a user, optionally keeping the current one. Commits."""
    statement = update(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    if keep is not None:
        statement = statement.where(AuthSession.id != keep)
    revoked = (
        await db.execute(statement.values(revoked_at=datetime.now(UTC)).returning(AuthSession.id))
    ).scalars().all()
    await db.commit()
    await revoke_access(list(revoked))


async def logout(db: AsyncSession, raw: str) -> None:
    row = await _find_token(db, raw)
    if row is not None:
        await _revoke_session(db, row.session_id)