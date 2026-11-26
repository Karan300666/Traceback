import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    DUMMY_HASH,
    codes_match,
    hash_code,
    hash_password,
    hash_token,
    new_verification_code,
    new_verification_token,
    verify_password,
)
from app.db.models import EmailVerificationToken, User
from app.db.session import SessionLocal
from app.jobs.enqueue import enqueue_account_exists_email, enqueue_verification_email
from app.services.email import send_account_exists_email, send_verification_email
from app.services.google_signin import GoogleIdentity, GoogleSignInError
from app.services.sessions import revoke_all_sessions

log = structlog.get_logger()


class InvalidCredentials(Exception):
    pass


class EmailNotVerified(Exception):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    result = await session.execute(select(User).where(User.email == normalize_email(email)))
    return result.scalar_one_or_none()


# ---------- signup ----------


async def signup(session: AsyncSession, email: str, name: str, password: str) -> None:
    password_hash = await hash_password(password)
    existing = await get_user_by_email(session, email)

    if existing is not None and existing.email_verified_at is not None:
        # Same response as a new signup; the owner gets a heads-up email instead.
        await enqueue_account_exists_email(existing.id)
        return

    if existing is None:
        user = User(email=normalize_email(email), name=name.strip(), password_hash=password_hash)
        session.add(user)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            return
    else:
        # Unverified account: the newest signup replaces the earlier name and password.
        existing.name = name.strip()
        existing.password_hash = password_hash
        user = existing

    await session.commit()
    await enqueue_verification_email(user.id)


async def resend_verification(session: AsyncSession, email: str) -> None:
    user = await get_user_by_email(session, email)
    if user is not None and user.email_verified_at is None:
        await enqueue_verification_email(user.id)


# ---------- emails (run in the worker) ----------


async def _issue_verification(session: AsyncSession, user_id: uuid.UUID) -> tuple[str, str]:
    """Replace any earlier link and code with fresh ones. The caller commits."""
    settings = get_settings()
    raw, token_hash = new_verification_token()
    code = new_verification_code()
    await session.execute(
        delete(EmailVerificationToken).where(EmailVerificationToken.user_id == user_id)
    )
    session.add(
        EmailVerificationToken(
            user_id=user_id,
            token_hash=token_hash,
            code_hash=hash_code(user_id, code),
            expires_at=datetime.now(UTC) + timedelta(minutes=settings.verification_ttl_minutes),
        )
    )
    return raw, code


async def deliver_verification_email(user_id: uuid.UUID) -> None:
    settings = get_settings()
    async with SessionLocal() as session:
        user = await session.get(User, user_id)
        if user is None or user.email_verified_at is not None:
            return
        raw, code = await _issue_verification(session, user.id)
        await session.commit()
        email, name = user.email, user.name
    await send_verification_email(
        email,
        name,
        link=f"{settings.frontend_origin}/verify-email?token={raw}",
        code=code,
        ttl_minutes=settings.verification_ttl_minutes,
    )


async def deliver_account_exists_email(user_id: uuid.UUID) -> None:
    settings = get_settings()
    async with SessionLocal() as session:
        user = await session.get(User, user_id)
        if user is None:
            return
        email, name = user.email, user.name
    await send_account_exists_email(
        email,
        name,
        login_url=f"{settings.frontend_origin}/login",
        reset_url=f"{settings.frontend_origin}/forgot-password",
    )


# ---------- verifying ----------


async def _complete_verification(session: AsyncSession, row: EmailVerificationToken) -> User | None:
    # Claim this row. A second request racing with this one deletes 0 rows and fails.
    claimed = cast(
        "CursorResult[Any]",
        await session.execute(
            delete(EmailVerificationToken).where(EmailVerificationToken.id == row.id)
        ),
    )
    if claimed.rowcount != 1:
        await session.rollback()
        return None

    user = await session.get(User, row.user_id)
    if user is None:
        await session.rollback()
        return None

    user.email_verified_at = datetime.now(UTC)
    await session.execute(
        delete(EmailVerificationToken).where(EmailVerificationToken.user_id == user.id)
    )
    await session.commit()
    return user


async def verify_email(session: AsyncSession, raw_token: str) -> User | None:
    row = (
        await session.execute(
            select(EmailVerificationToken).where(
                EmailVerificationToken.token_hash == hash_token(raw_token),
                EmailVerificationToken.expires_at > datetime.now(UTC),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    return await _complete_verification(session, row)


async def verify_email_code(session: AsyncSession, email: str, code: str) -> User | None:
    max_attempts = get_settings().verification_code_max_attempts
    user = await get_user_by_email(session, email)
    if user is None or user.email_verified_at is not None:
        return None

    row = (
        await session.execute(
            select(EmailVerificationToken).where(
                EmailVerificationToken.user_id == user.id,
                EmailVerificationToken.expires_at > datetime.now(UTC),
            )
        )
    ).scalar_one_or_none()
    if row is None or row.attempts >= max_attempts:
        return None

    if not codes_match(row.code_hash, user.id, code):
        attempts = (
            await session.execute(
                update(EmailVerificationToken)
                .where(EmailVerificationToken.id == row.id)
                .values(attempts=EmailVerificationToken.attempts + 1)
                .returning(EmailVerificationToken.attempts)
            )
        ).scalar_one_or_none()
        if attempts is not None and attempts >= max_attempts:
            # Too many wrong codes: this link and code are dead. The user must request new ones.
            await session.execute(
                delete(EmailVerificationToken).where(EmailVerificationToken.id == row.id)
            )
            log.warning("verification_code_locked")
        await session.commit()
        return None

    return await _complete_verification(session, row)


# ---------- login ----------


async def check_credentials(session: AsyncSession, email: str, password: str) -> User:
    user = await get_user_by_email(session, email)
    if user is None or user.password_hash is None:
        await verify_password(password, DUMMY_HASH)
        raise InvalidCredentials
    if not await verify_password(password, user.password_hash):
        raise InvalidCredentials
    if user.email_verified_at is None:
        raise EmailNotVerified
    return user


async def claim_if_unverified(session: AsyncSession, user: User) -> None:
    """The caller just proved they own this email (through Google or an emailed code).

    If the account was never verified, whoever chose its password never proved that,
    so the password is removed and any sessions are ended. Commits when it changes anything.
    """
    if user.email_verified_at is not None:
        return
    user.email_verified_at = datetime.now(UTC)
    user.password_hash = None
    await session.execute(
        delete(EmailVerificationToken).where(EmailVerificationToken.user_id == user.id)
    )
    await session.flush()
    await revoke_all_sessions(session, user.id)  # commits
    log.info("unverified_account_claimed")


async def sign_in_with_google(session: AsyncSession, identity: GoogleIdentity) -> User:
    linked = (
        await session.execute(select(User).where(User.google_sub == identity.sub))
    ).scalar_one_or_none()
    if linked is not None:
        return linked

    user = await get_user_by_email(session, identity.email)
    if user is None:
        user = User(
            email=identity.email,
            name=identity.name,
            password_hash=None,
            email_verified_at=datetime.now(UTC),
            google_sub=identity.sub,
        )
        session.add(user)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise GoogleSignInError("conflict") from exc
        log.info("user_created_with_google")
        return user

    if user.google_sub is not None:
        raise GoogleSignInError("conflict")  # this email belongs to a different Google account

    await claim_if_unverified(session, user)
    user.google_sub = identity.sub
    await session.commit()
    log.info("google_linked")
    return user