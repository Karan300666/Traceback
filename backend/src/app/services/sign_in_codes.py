import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import codes_match, hash_code, new_verification_code
from app.db.models import SignInCode, User
from app.db.session import SessionLocal
from app.jobs.enqueue import enqueue_sign_in_code_email
from app.services.auth import claim_if_unverified, get_user_by_email
from app.services.email import send_sign_in_code_email

log = structlog.get_logger()
PURPOSE = "signin-code"


async def request_code(session: AsyncSession, email: str) -> None:
    """Same response whether or not the account exists."""
    user = await get_user_by_email(session, email)
    if user is not None:
        await enqueue_sign_in_code_email(user.id)


async def deliver_sign_in_code(user_id: uuid.UUID) -> None:
    """Runs in the worker. Raises EmailSendError, so the job is retried."""
    settings = get_settings()
    code = new_verification_code()
    async with SessionLocal() as session:
        user = await session.get(User, user_id)
        if user is None:
            return
        await session.execute(delete(SignInCode).where(SignInCode.user_id == user.id))
        session.add(
            SignInCode(
                user_id=user.id,
                code_hash=hash_code(user.id, code, PURPOSE),
                expires_at=datetime.now(UTC) + timedelta(minutes=settings.sign_in_code_ttl_minutes),
            )
        )
        await session.commit()
        email, name = user.email, user.name
    await send_sign_in_code_email(email, name, code, settings.sign_in_code_ttl_minutes)


async def verify_code(session: AsyncSession, email: str, code: str) -> User | None:
    max_attempts = get_settings().sign_in_code_max_attempts
    user = await get_user_by_email(session, email)
    if user is None:
        return None

    row = (
        await session.execute(
            select(SignInCode).where(
                SignInCode.user_id == user.id, SignInCode.expires_at > datetime.now(UTC)
            )
        )
    ).scalar_one_or_none()
    if row is None or row.attempts >= max_attempts:
        return None

    if not codes_match(row.code_hash, user.id, code, PURPOSE):
        attempts = (
            await session.execute(
                update(SignInCode)
                .where(SignInCode.id == row.id)
                .values(attempts=SignInCode.attempts + 1)
                .returning(SignInCode.attempts)
            )
        ).scalar_one_or_none()
        if attempts is not None and attempts >= max_attempts:
            await session.execute(delete(SignInCode).where(SignInCode.id == row.id))
            log.warning("sign_in_code_locked")
        await session.commit()
        return None

    claimed = cast(
        "CursorResult[Any]",
        await session.execute(delete(SignInCode).where(SignInCode.id == row.id)),
    )
    if claimed.rowcount != 1:
        await session.rollback()
        return None

    await claim_if_unverified(session, user)
    await session.commit()
    return user