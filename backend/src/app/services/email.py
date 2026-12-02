import asyncio

import resend
import structlog
from resend.exceptions import ResendError

from app.core.config import get_settings
from app.services.email_templates import (
    EmailContent,
    account_deleted_email,
    account_deletion_code_email,
    account_exists_email,
    password_changed_email,
    password_reset_email,
    sign_in_code_email,
    verification_email,
)

log = structlog.get_logger()


class EmailSendError(Exception):
    """Resend's error type and HTTP status only: its message can contain the recipient's address."""

    def __init__(self, error_type: str, status: str | None = None) -> None:
        super().__init__(error_type if status is None else f"{error_type} (HTTP {status})")
        self.error_type = error_type
        self.status = status


def _send_sync(to: str, content: EmailContent) -> None:
    settings = get_settings()
    if settings.resend_api_key is None:
        raise EmailSendError("not_configured")
    resend.api_key = settings.resend_api_key.get_secret_value()
    params: resend.Emails.SendParams = {
        "from": settings.email_from,
        "to": [to],
        "subject": content.subject,
        "html": content.html,
        "text": content.text,
    }
    try:
        resend.Emails.send(params)
    except ResendError as exc:
        # e.g. validation_error (HTTP 403): the test sender onboarding@resend.dev only delivers to
        # the Resend account's own address. See resend.com/docs/api-reference/errors.
        raise EmailSendError(exc.error_type or "unknown", str(exc.code)) from None


async def send_email(to: str, content: EmailContent) -> None:
    try:
        await asyncio.to_thread(_send_sync, to, content)
    except EmailSendError as exc:
        log.error(  # never log addresses or codes
            "email_send_failed",
            subject=content.subject.split(" ")[-1],
            error_type=exc.error_type,
            status=exc.status,
        )
        raise


async def send_verification_email(to: str, name: str, link: str, code: str, ttl_minutes: int) -> None:
    await send_email(to, verification_email(name, link, code, ttl_minutes))


async def send_account_exists_email(to: str, name: str, login_url: str, reset_url: str) -> None:
    await send_email(to, account_exists_email(name, login_url, reset_url))


async def send_password_reset_email(to: str, name: str, link: str, ttl_minutes: int) -> None:
    await send_email(to, password_reset_email(name, link, ttl_minutes))


async def send_password_changed_email(to: str, name: str, reset_url: str) -> None:
    await send_email(to, password_changed_email(name, reset_url))

async def send_sign_in_code_email(to: str, name: str, code: str, ttl_minutes: int) -> None:
    await send_email(to, sign_in_code_email(name, code, ttl_minutes))


async def send_account_deletion_code_email(to: str, name: str, code: str, ttl_minutes: int) -> None:
    await send_email(to, account_deletion_code_email(name, code, ttl_minutes))


async def send_account_deleted_email(
    to: str, name: str, deleted_at: str, signup_url: str, jira_apps_url: str | None
) -> None:
    await send_email(to, account_deleted_email(name, deleted_at, signup_url, jira_apps_url))
