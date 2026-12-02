"""A failed send logs Resend's error type and status, never the recipient's address."""

from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr
from resend.exceptions import ResendError
from structlog.testing import capture_logs

from app.services import email
from app.services.email_templates import sign_in_code_email

ADDRESS = "someone@example.invalid"


def _settings(api_key: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        resend_api_key=SecretStr(api_key) if api_key else None,
        email_from="onboarding@resend.dev",
    )


async def test_resend_error_is_logged_with_type_and_status_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(params: Any) -> None:
        raise ResendError(
            code=403,
            error_type="validation_error",
            message=f"You can only send testing emails to your own email address ({ADDRESS}).",
            suggested_action="",
        )

    monkeypatch.setattr(email, "get_settings", lambda: _settings("re_test"))
    monkeypatch.setattr(email.resend.Emails, "send", refuse)

    with capture_logs() as logs, pytest.raises(email.EmailSendError) as raised:
        await email.send_email(ADDRESS, sign_in_code_email("Pat", "123456", 10))

    assert (raised.value.error_type, raised.value.status) == ("validation_error", "403")
    assert raised.value.__cause__ is None  # Resend's message is not chained into tracebacks
    [entry] = [log for log in logs if log["event"] == "email_send_failed"]
    assert entry["error_type"] == "validation_error"
    assert entry["status"] == "403"
    assert ADDRESS not in str(raised.value)
    assert ADDRESS not in repr(entry) and "123456" not in repr(entry)


async def test_missing_key_is_logged_as_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(email, "get_settings", lambda: _settings(None))

    with capture_logs() as logs, pytest.raises(email.EmailSendError):
        await email.send_email(ADDRESS, sign_in_code_email("Pat", "123456", 10))

    [entry] = [log for log in logs if log["event"] == "email_send_failed"]
    assert entry["error_type"] == "not_configured"
    assert entry["status"] is None
