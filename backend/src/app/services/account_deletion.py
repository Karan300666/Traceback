"""Deleting an account: re-authentication, then revoke, sign out, notify and delete.

Accounts with a password confirm with it. Accounts without one (Google or email-code only)
confirm with a 6-digit code sent by email, stored like sign-in codes but hashed with its own
purpose, so a sign-in code can never delete an account and a deletion code can never sign in.
"""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    codes_match,
    hash_code,
    new_verification_code,
    verify_password,
)
from app.db.models import AccountDeletionCode, Provider, User
from app.db.session import SessionLocal
from app.jobs.enqueue import enqueue_account_deletion_code_email
from app.services import connections as connections_service
from app.services.email import (
    EmailSendError,
    send_account_deleted_email,
    send_account_deletion_code_email,
)
from app.services.sessions import revoke_all_sessions

log = structlog.get_logger()

PURPOSE = "account-deletion"
EMAIL_ATTEMPTS = 3
EMAIL_RETRY_DELAYS = (0.5, 1.0)  # seconds before the 2nd and 3rd attempt


class UserNotFound(Exception):
    pass


class HasPassword(Exception):
    """The account has a password: it confirms with that, not with an emailed code."""


class ProofRequired(Exception):
    """The request did not carry the proof this account needs (password or code)."""

    def __init__(self, needed: str) -> None:
        super().__init__(needed)
        self.needed = needed


class WrongProof(Exception):
    """Wrong password, or a wrong, expired or used-up code."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind  # "current_password" or "code"


# ---------- deletion code (accounts without a password) ----------


async def request_code(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Raises UserNotFound, HasPassword, or EnqueueError when the email cannot be queued."""
    user = await session.get(User, user_id)
    if user is None:
        raise UserNotFound
    if user.password_hash is not None:
        raise HasPassword
    await enqueue_account_deletion_code_email(user.id)


async def deliver_deletion_code(user_id: uuid.UUID) -> None:
    """Runs in the worker. Raises EmailSendError, so the job is retried."""
    settings = get_settings()
    code = new_verification_code()
    async with SessionLocal() as session:
        user = await session.get(User, user_id)
        if user is None or user.password_hash is not None:
            return  # deleted meanwhile, or set a password: nothing to send
        await session.execute(delete(AccountDeletionCode).where(AccountDeletionCode.user_id == user.id))
        session.add(
            AccountDeletionCode(
                user_id=user.id,
                code_hash=hash_code(user.id, code, PURPOSE),
                expires_at=datetime.now(UTC) + timedelta(minutes=settings.sign_in_code_ttl_minutes),
            )
        )
        await session.commit()
        email, name = user.email, user.name
    await send_account_deletion_code_email(email, name, code, settings.sign_in_code_ttl_minutes)


async def _consume_code(session: AsyncSession, user_id: uuid.UUID, code: str) -> bool:
    max_attempts = get_settings().sign_in_code_max_attempts
    row = (
        await session.execute(
            select(AccountDeletionCode).where(
                AccountDeletionCode.user_id == user_id,
                AccountDeletionCode.expires_at > datetime.now(UTC),
            )
        )
    ).scalar_one_or_none()
    if row is None or row.attempts >= max_attempts:
        return False

    if not codes_match(row.code_hash, user_id, code, PURPOSE):
        attempts = (
            await session.execute(
                update(AccountDeletionCode)
                .where(AccountDeletionCode.id == row.id)
                .values(attempts=AccountDeletionCode.attempts + 1)
                .returning(AccountDeletionCode.attempts)
            )
        ).scalar_one_or_none()
        if attempts is not None and attempts >= max_attempts:
            await session.execute(delete(AccountDeletionCode).where(AccountDeletionCode.id == row.id))
            log.warning("account_deletion_code_locked")
        await session.commit()
        return False

    # Claim the code: of two racing requests, only one deletes the row.
    claimed = cast(
        "CursorResult[Any]",
        await session.execute(delete(AccountDeletionCode).where(AccountDeletionCode.id == row.id)),
    )
    if claimed.rowcount != 1:
        await session.rollback()
        return False
    await session.commit()
    return True


# ---------- deleting ----------


@dataclass(frozen=True)
class _Recipient:
    email: str
    name: str


async def verify_proof(
    session: AsyncSession, user_id: uuid.UUID, current_password: str | None, code: str | None
) -> None:
    """Step a. Raises UserNotFound, ProofRequired or WrongProof."""
    user = await session.get(User, user_id)
    if user is None:
        raise UserNotFound
    if user.password_hash is not None:
        if not current_password:
            raise ProofRequired("current_password")
        if not await verify_password(current_password, user.password_hash):
            raise WrongProof("current_password")
        return
    if not code:
        raise ProofRequired("code")
    if not await _consume_code(session, user.id, code):
        raise WrongProof("code")


def _format_time(moment: datetime) -> str:
    return f"{moment.day} {moment:%B %Y} at {moment:%H:%M} UTC"


async def _send_deleted_email(recipient: _Recipient, deleted_at: datetime, providers: list[Provider]) -> bool:
    """Step d: sent directly (the worker could not look up a deleted user), a few quick tries.
    Never raises: a failed email must not block the deletion."""
    settings = get_settings()
    for attempt in range(1, EMAIL_ATTEMPTS + 1):
        try:
            await send_account_deleted_email(
                recipient.email,
                recipient.name,
                deleted_at=_format_time(deleted_at),
                signup_url=f"{settings.frontend_origin}/signup",
                jira_apps_url=(
                    connections_service.ATLASSIAN_APPS_URL if Provider.JIRA in providers else None
                ),
            )
            return True
        except EmailSendError as exc:
            error = exc.error_type
            if error == "not_configured":
                break  # retrying cannot help
        except Exception as exc:  # noqa: BLE001 - e.g. a network error inside the Resend client
            error = type(exc).__name__
        if attempt < EMAIL_ATTEMPTS:
            await asyncio.sleep(EMAIL_RETRY_DELAYS[attempt - 1])
    log.error("account_deleted_email_failed", attempts=attempt, error=error)  # never the address
    return False


async def delete_account(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Steps b to e, after verify_proof succeeded. Only the final delete can raise."""
    providers = await connections_service.revoke_all_at_providers(user_id)  # b
    await revoke_all_sessions(session, user_id)  # c: commits, then denies their access tokens

    row = (await session.execute(select(User.email, User.name).where(User.id == user_id))).one_or_none()
    if row is None:
        return  # a racing request already deleted it
    recipient = _Recipient(email=row.email, name=row.name)
    deleted_at = datetime.now(UTC)
    email_sent = await _send_deleted_email(recipient, deleted_at, providers)  # d

    # e: one statement in one transaction; ON DELETE CASCADE removes conversations, messages,
    # memories, sessions, refresh tokens, codes, verification and reset tokens, and connections.
    await session.execute(delete(User).where(User.id == user_id))
    await session.commit()
    log.info("account_deleted", connections=len(providers), email_sent=email_sent)
