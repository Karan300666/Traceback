import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import delete, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    hash_password,
    hash_token,
    new_verification_token,
    verify_password,
)
from app.db.models import EmailVerificationToken, PasswordResetToken, User
from app.db.session import SessionLocal
from app.jobs.enqueue import (
    enqueue_password_changed_email,
    enqueue_password_reset_email,
)
from app.services.auth import get_user_by_email
from app.services.email import send_password_changed_email, send_password_reset_email
from app.services.sessions import revoke_all_sessions

log = structlog.get_logger()


class InvalidResetToken(Exception):
    pass


class WrongPassword(Exception):
    pass


class SamePassword(Exception):
    pass


# ---------- forgot password ----------


async def request_reset(session: AsyncSession, email: str) -> None:
    """Same response whether or not the account exists."""
    user = await get_user_by_email(session, email)
    if user is not None:
        await enqueue_password_reset_email(user.id)


async def deliver_reset_email(user_id: uuid.UUID) -> None:
    """Runs in the worker. Raises EmailSendError, so the job is retried."""
    settings = get_settings()
    async with SessionLocal() as session:
        user = await session.get(User, user_id)
        if user is None:
            return
        raw, token_hash = new_verification_token()
        await session.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
        session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=datetime.now(UTC) + timedelta(minutes=settings.password_reset_ttl_minutes),
            )
        )
        await session.commit()
        email, name = user.email, user.name
    await send_password_reset_email(
        email,
        name,
        link=f"{settings.frontend_origin}/reset-password?token={raw}",
        ttl_minutes=settings.password_reset_ttl_minutes,
    )


async def deliver_password_changed_email(user_id: uuid.UUID) -> None:
    settings = get_settings()
    async with SessionLocal() as session:
        user = await session.get(User, user_id)
        if user is None:
            return
        email, name = user.email, user.name
    await send_password_changed_email(email, name, reset_url=f"{settings.frontend_origin}/forgot-password")


# ---------- reset ----------


async def reset_password(session: AsyncSession, raw_token: str, new_password: str) -> User:
    now = datetime.now(UTC)
    row = (
        await session.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.token_hash == hash_token(raw_token),
                PasswordResetToken.expires_at > now,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise InvalidResetToken

    claimed = cast(
        "CursorResult[Any]",
        await session.execute(delete(PasswordResetToken).where(PasswordResetToken.id == row.id)),
    )
    user = await session.get(User, row.user_id)
    if claimed.rowcount != 1 or user is None:
        await session.rollback()
        raise InvalidResetToken

    user.password_hash = await hash_password(new_password)
    if user.email_verified_at is None:
        user.email_verified_at = now  # the link proves the user owns this email
    await session.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    await session.execute(delete(EmailVerificationToken).where(EmailVerificationToken.user_id == user.id))
    await session.flush()

    await revoke_all_sessions(session, user.id)  # commits
    await enqueue_password_changed_email(user.id)
    log.info("password_reset")
    return user


# ---------- change (signed in) ----------


async def change_password(
    session: AsyncSession,
    user_id: uuid.UUID,
    current_session_id: uuid.UUID | None,
    current_password: str,
    new_password: str,
) -> None:
    user = await session.get(User, user_id)
    if user is None or user.password_hash is None:
        raise WrongPassword
    if not await verify_password(current_password, user.password_hash):
        raise WrongPassword
    if await verify_password(new_password, user.password_hash):
        raise SamePassword

    user.password_hash = await hash_password(new_password)
    await session.flush()
    await revoke_all_sessions(session, user.id, keep=current_session_id)  # commits
    await enqueue_password_changed_email(user.id)
    log.info("password_changed")