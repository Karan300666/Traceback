import asyncio

import resend
import structlog
from resend.exceptions import ResendError

from app.core.config import get_settings
from app.services.email_templates import (
    EmailContent,
    account_exists_email,
    password_changed_email,
    password_reset_email,
    sign_in_code_email,
    verification_email,
)

log = structlog.get_logger()


class EmailSendError(Exception):
    pass


def _send_sync(to: str, content: EmailContent) -> None:
    settings = get_settings()
    if settings.resend_api_key is None:
        raise EmailSendError("RESEND_API_KEY is not configured")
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
        raise EmailSendError(str(exc)) from exc


async def send_email(to: str, content: EmailContent) -> None:
    try:
        await asyncio.to_thread(_send_sync, to, content)
    except EmailSendError:
        log.error("email_send_failed", subject=content.subject.split(" ")[-1])  # never log addresses or codes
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