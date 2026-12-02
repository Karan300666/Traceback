from datetime import UTC, datetime, timedelta
from typing import Any, cast

import structlog
from sqlalchemy import delete, or_
from sqlalchemy.engine import CursorResult

from app.core.config import get_settings
from app.db.models import (
    AccountDeletionCode,
    AuthSession,
    EmailVerificationToken,
    Memory,
    PasswordResetToken,
    RefreshToken,
    SignInCode,
)
from app.db.session import SessionLocal

log = structlog.get_logger()

REVOKED_RETENTION = timedelta(days=30)


async def cleanup_expired_rows() -> None:
    now = datetime.now(UTC)
    max_age = timedelta(days=get_settings().session_max_days + 1)

    async with SessionLocal() as session:
        statements = {
            "verification_tokens": delete(EmailVerificationToken).where(
                EmailVerificationToken.expires_at < now
            ),
            # Deleting a session also deletes its refresh tokens (ON DELETE CASCADE).
            "sessions": delete(AuthSession).where(
                or_(
                    AuthSession.revoked_at < now - REVOKED_RETENTION,
                    AuthSession.created_at < now - max_age,
                )
            ),
            "refresh_tokens": delete(RefreshToken).where(
                RefreshToken.expires_at < now - timedelta(days=1)
            ),
            "memories": delete(Memory).where(Memory.expires_at < now),
            "password_reset_tokens": delete(PasswordResetToken).where(
                PasswordResetToken.expires_at < now
            ),
            "sign_in_codes": delete(SignInCode).where(SignInCode.expires_at < now),
            "account_deletion_codes": delete(AccountDeletionCode).where(
                AccountDeletionCode.expires_at < now
            ),
        }
        counts: dict[str, int] = {}
        for name, statement in statements.items():
            result = cast("CursorResult[Any]", await session.execute(statement))
            counts[name] = result.rowcount
        await session.commit()

    log.info("cleanup_done", **counts)