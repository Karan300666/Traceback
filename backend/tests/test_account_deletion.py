"""Account deletion: re-authentication, the cascade, best-effort revoke and email, and jobs that
run after the user is gone."""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import Select, func, select, update
from structlog.testing import capture_logs

from app.core.crypto import encrypt
from app.core.security import hash_password, hash_token
from app.db.models import (
    AccountDeletionCode,
    AuthSession,
    Connection,
    ConnectionStatus,
    Conversation,
    EmailVerificationToken,
    Memory,
    MemoryType,
    Message,
    MessageRole,
    PasswordResetToken,
    Provider,
    RefreshToken,
    SignInCode,
    User,
)
from app.db.session import SessionLocal
from app.memory import extract
from app.services import account_deletion, email, sessions
from app.services import connections as connections_service

PASSWORD = "correct horse battery"


@dataclass
class Fakes:
    revoked: list[Provider] = field(default_factory=list)
    deleted_emails: list[dict[str, Any]] = field(default_factory=list)
    codes: list[str] = field(default_factory=list)
    enqueued: list[uuid.UUID] = field(default_factory=list)


@pytest.fixture(autouse=True)
def fakes(monkeypatch: pytest.MonkeyPatch) -> Fakes:
    """No test here reaches Google, Notion, Resend or the job queue."""
    state = Fakes()

    async def revoke(conn: Connection) -> None:
        state.revoked.append(conn.provider)

    async def send_deleted(to: str, name: str, **kwargs: Any) -> None:
        state.deleted_emails.append({"to": to, "name": name, **kwargs})

    async def send_code(to: str, name: str, code: str, ttl_minutes: int) -> None:
        state.codes.append(code)

    async def enqueue(user_id: uuid.UUID) -> None:
        state.enqueued.append(user_id)

    monkeypatch.setattr(connections_service, "_revoke_at_provider", revoke)
    monkeypatch.setattr(account_deletion, "send_account_deleted_email", send_deleted)
    monkeypatch.setattr(account_deletion, "send_account_deletion_code_email", send_code)
    monkeypatch.setattr(account_deletion, "enqueue_account_deletion_code_email", enqueue)
    monkeypatch.setattr(account_deletion, "EMAIL_RETRY_DELAYS", (0, 0))
    return state


MakeAccount = Callable[..., Awaitable[uuid.UUID]]


@pytest.fixture
async def make_account() -> AsyncIterator[MakeAccount]:
    created: list[uuid.UUID] = []

    async def _make(*, password: str | None = None) -> uuid.UUID:
        async with SessionLocal() as db:
            user = User(
                email=f"pytest-{uuid.uuid4().hex}@example.invalid",
                name="Pytest",
                password_hash=await hash_password(password) if password else None,
                email_verified_at=datetime.now(UTC),
            )
            db.add(user)
            await db.commit()
            created.append(user.id)
            return user.id

    yield _make

    async with SessionLocal() as db:  # those the test did not delete
        for user_id in created:
            user = await db.get(User, user_id)
            if user is not None:
                await db.delete(user)
        await db.commit()


async def _login(user_id: uuid.UUID) -> str:
    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        assert user is not None
        return (await sessions.start_session(db, user)).access_token


async def _delete_directly(user_id: uuid.UUID) -> None:
    async with SessionLocal() as db:
        await account_deletion.delete_account(db, user_id)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _delete(client: httpx.AsyncClient, token: str, **body: str) -> httpx.Response:
    return await client.request("DELETE", "/auth/account", json=body, headers=_bearer(token))


async def _populate(user_id: uuid.UUID) -> None:
    """One row in every table that hangs off a user."""
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        conversation = Conversation(user_id=user_id, title="Plans")
        db.add(conversation)
        await db.flush()
        db.add_all(
            [
                Message(conversation_id=conversation.id, role=MessageRole.USER, content="Hi"),
                Message(conversation_id=conversation.id, role=MessageRole.ASSISTANT, content="Hello"),
                Memory(user_id=user_id, text="Works on Kestrel", type=MemoryType.PROJECT, embedding=[0.1] * 1536),
                EmailVerificationToken(
                    user_id=user_id, token_hash=hash_token(uuid.uuid4().hex), expires_at=now + timedelta(hours=1)
                ),
                PasswordResetToken(
                    user_id=user_id, token_hash=hash_token(uuid.uuid4().hex), expires_at=now + timedelta(hours=1)
                ),
                SignInCode(user_id=user_id, code_hash="0" * 64, expires_at=now + timedelta(minutes=10)),
                Connection(
                    user_id=user_id,
                    provider=Provider.GMAIL,
                    status=ConnectionStatus.ACTIVE,
                    access_token_enc=encrypt("gmail-access"),
                    refresh_token_enc=encrypt("gmail-refresh"),
                ),
                Connection(
                    user_id=user_id,
                    provider=Provider.JIRA,
                    status=ConnectionStatus.ACTIVE,
                    access_token_enc=encrypt("jira-access"),
                    refresh_token_enc=encrypt("jira-refresh"),
                ),
            ]
        )
        await db.commit()


async def _row_counts(user_id: uuid.UUID) -> dict[str, int]:
    async def count(statement: Select[Any]) -> int:
        async with SessionLocal() as db:
            return int((await db.execute(statement)).scalar_one())

    conversations = select(Conversation.id).where(Conversation.user_id == user_id)
    auth_sessions = select(AuthSession.id).where(AuthSession.user_id == user_id)
    counts = {
        "users": await count(select(func.count()).select_from(User).where(User.id == user_id)),
        "messages": await count(
            select(func.count()).select_from(Message).where(Message.conversation_id.in_(conversations))
        ),
        "refresh_tokens": await count(
            select(func.count()).select_from(RefreshToken).where(RefreshToken.session_id.in_(auth_sessions))
        ),
    }
    for model in (
        Conversation,
        Memory,
        EmailVerificationToken,
        PasswordResetToken,
        SignInCode,
        AccountDeletionCode,
        Connection,
        AuthSession,
    ):
        counts[model.__tablename__] = await count(
            select(func.count()).select_from(model).where(model.user_id == user_id)
        )
    return counts


async def _issue_code(user_id: uuid.UUID, fakes: Fakes) -> str:
    await account_deletion.deliver_deletion_code(user_id)
    return fakes.codes[-1]


# ---------- re-authentication ----------


async def test_wrong_password_keeps_the_account(client: httpx.AsyncClient, make_account: MakeAccount) -> None:
    user = await make_account(password=PASSWORD)
    token = await _login(user)

    response = await _delete(client, token, current_password="not the password")

    assert response.status_code == 400
    assert response.json()["detail"] == "Current password is incorrect"
    assert (await _row_counts(user))["users"] == 1
    assert (await client.get("/auth/me", headers=_bearer(token))).status_code == 200


async def test_a_password_account_cannot_use_a_code_instead(
    client: httpx.AsyncClient, make_account: MakeAccount
) -> None:
    user = await make_account(password=PASSWORD)
    token = await _login(user)

    response = await _delete(client, token, code="123456")

    assert response.status_code == 422
    assert (await _row_counts(user))["users"] == 1


async def test_failed_attempts_are_rate_limited_per_user(
    client: httpx.AsyncClient, make_account: MakeAccount
) -> None:
    user = await make_account(password=PASSWORD)
    token = await _login(user)

    for _ in range(5):
        assert (await _delete(client, token, current_password="wrong")).status_code == 400
    response = await _delete(client, token, current_password=PASSWORD)  # even the right one

    assert response.status_code == 429
    assert (await _row_counts(user))["users"] == 1


async def test_wrong_code_keeps_the_account(
    client: httpx.AsyncClient, make_account: MakeAccount, fakes: Fakes
) -> None:
    user = await make_account()
    token = await _login(user)
    code = await _issue_code(user, fakes)
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"

    response = await _delete(client, token, code=wrong)

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid or expired code"
    assert (await _row_counts(user))["users"] == 1


async def test_expired_code_keeps_the_account(
    client: httpx.AsyncClient, make_account: MakeAccount, fakes: Fakes
) -> None:
    user = await make_account()
    token = await _login(user)
    code = await _issue_code(user, fakes)
    async with SessionLocal() as db:
        await db.execute(
            update(AccountDeletionCode)
            .where(AccountDeletionCode.user_id == user)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await db.commit()

    response = await _delete(client, token, code=code)

    assert response.status_code == 400
    assert (await _row_counts(user))["users"] == 1


async def test_a_sign_in_code_hash_does_not_confirm_deletion(make_account: MakeAccount) -> None:
    """Same code, different purpose: the hashes differ, so one cannot stand in for the other."""
    from app.core.security import hash_code

    user = await make_account()
    assert hash_code(user, "123456", account_deletion.PURPOSE) != hash_code(user, "123456", "signin-code")


# ---------- the deletion code endpoint ----------


async def test_requesting_a_code_queues_the_email(
    client: httpx.AsyncClient, make_account: MakeAccount, fakes: Fakes
) -> None:
    user = await make_account()
    token = await _login(user)

    response = await client.post("/auth/account/deletion-code", headers=_bearer(token))

    assert response.status_code == 202
    assert fakes.enqueued == [user]


async def test_a_password_account_gets_no_code(
    client: httpx.AsyncClient, make_account: MakeAccount, fakes: Fakes
) -> None:
    user = await make_account(password=PASSWORD)
    token = await _login(user)

    response = await client.post("/auth/account/deletion-code", headers=_bearer(token))

    assert response.status_code == 409
    assert fakes.enqueued == []


async def test_the_code_job_replaces_the_previous_code(make_account: MakeAccount, fakes: Fakes) -> None:
    user = await make_account()
    await _issue_code(user, fakes)
    await _issue_code(user, fakes)

    assert (await _row_counts(user))["account_deletion_codes"] == 1


# ---------- deleting ----------


async def test_password_deletion_removes_every_row_and_leaves_others_alone(
    client: httpx.AsyncClient, make_account: MakeAccount, fakes: Fakes
) -> None:
    user = await make_account(password=PASSWORD)
    other = await make_account(password=PASSWORD)
    await _populate(user)
    await _populate(other)
    token = await _login(user)
    other_token = await _login(other)
    async with SessionLocal() as db:  # a pending deletion code is removed too
        db.add(AccountDeletionCode(user_id=user, code_hash="1" * 64, expires_at=datetime.now(UTC) + timedelta(minutes=5)))
        await db.commit()
    other_before = await _row_counts(other)

    response = await _delete(client, token, current_password=PASSWORD)

    assert response.status_code == 204
    assert all(n == 0 for n in (await _row_counts(user)).values()), await _row_counts(user)
    assert await _row_counts(other) == other_before
    assert all(n > 0 for name, n in other_before.items() if name != "account_deletion_codes")
    assert (await client.get("/auth/me", headers=_bearer(other_token))).status_code == 200
    assert sorted(fakes.revoked) == [Provider.GMAIL, Provider.JIRA]
    [sent] = fakes.deleted_emails
    assert sent["to"].startswith("pytest-") and sent["name"] == "Pytest"
    assert "UTC" in sent["deleted_at"]
    assert sent["jira_apps_url"] == connections_service.ATLASSIAN_APPS_URL


async def test_code_deletion_removes_the_account(
    client: httpx.AsyncClient, make_account: MakeAccount, fakes: Fakes
) -> None:
    user = await make_account()
    await _populate(user)
    token = await _login(user)
    code = await _issue_code(user, fakes)

    response = await _delete(client, token, code=code)

    assert response.status_code == 204
    assert all(n == 0 for n in (await _row_counts(user)).values())


async def test_the_old_access_token_is_refused_right_after(
    client: httpx.AsyncClient, make_account: MakeAccount
) -> None:
    user = await make_account(password=PASSWORD)
    token = await _login(user)
    second_device = await _login(user)

    assert (await _delete(client, token, current_password=PASSWORD)).status_code == 204

    for old in (token, second_device):
        response = await client.get("/auth/me", headers=_bearer(old))
        assert response.status_code == 401
        assert response.json()["detail"] == "Session has ended"
    assert (await _delete(client, token, current_password=PASSWORD)).status_code == 401


async def test_a_provider_error_does_not_stop_the_deletion(
    client: httpx.AsyncClient, make_account: MakeAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def provider_down(conn: Connection) -> None:
        raise httpx.ConnectError("provider unreachable")

    monkeypatch.setattr(connections_service, "_revoke_at_provider", provider_down)
    user = await make_account(password=PASSWORD)
    await _populate(user)
    token = await _login(user)

    with capture_logs() as logs:
        response = await _delete(client, token, current_password=PASSWORD)

    assert response.status_code == 204
    assert (await _row_counts(user))["users"] == 0
    assert (await _row_counts(user))["connections"] == 0
    failures = [entry for entry in logs if entry["event"] == "provider_revoke_failed"]
    assert sorted(entry["provider"] for entry in failures) == ["gmail", "jira"]


async def test_an_email_failure_does_not_stop_the_deletion(
    client: httpx.AsyncClient, make_account: MakeAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[str] = []

    async def failing_send(to: str, name: str, **kwargs: Any) -> None:
        attempts.append(to)
        raise email.EmailSendError("application_error", "500")

    monkeypatch.setattr(account_deletion, "send_account_deleted_email", failing_send)
    user = await make_account(password=PASSWORD)
    token = await _login(user)
    address = (await client.get("/auth/me", headers=_bearer(token))).json()["email"]

    with capture_logs() as logs:
        response = await _delete(client, token, current_password=PASSWORD)

    assert response.status_code == 204
    assert (await _row_counts(user))["users"] == 0
    assert len(attempts) == account_deletion.EMAIL_ATTEMPTS == 3
    [entry] = [e for e in logs if e["event"] == "account_deleted_email_failed"]
    assert entry["error"] == "application_error"
    assert address not in repr(logs)


async def test_an_unexpected_email_error_does_not_stop_the_deletion(
    client: httpx.AsyncClient, make_account: MakeAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken_send(to: str, name: str, **kwargs: Any) -> None:
        raise OSError("network down")

    monkeypatch.setattr(account_deletion, "send_account_deleted_email", broken_send)
    user = await make_account(password=PASSWORD)
    token = await _login(user)

    response = await _delete(client, token, current_password=PASSWORD)

    assert response.status_code == 204
    assert (await _row_counts(user))["users"] == 0


# ---------- jobs that run after the user is gone ----------


async def test_queued_jobs_for_a_deleted_user_finish_quietly(
    make_account: MakeAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import auth as auth_service
    from app.services import conversations as conversations_service
    from app.services import passwords as passwords_service
    from app.services import sign_in_codes as sign_in_codes_service

    async def no_email(to: str, content: Any) -> None:
        raise AssertionError("no email may be sent for a deleted user")

    monkeypatch.setattr(email, "send_email", no_email)

    user = await make_account()
    async with SessionLocal() as db:
        conversation = Conversation(user_id=user)
        db.add(conversation)
        await db.flush()
        question = Message(conversation_id=conversation.id, role=MessageRole.USER, content="Hi")
        answer = Message(conversation_id=conversation.id, role=MessageRole.ASSISTANT, content="Hello")
        db.add_all([question, answer])
        await db.commit()
    await _delete_directly(user)
    assert (await _row_counts(user))["users"] == 0

    with capture_logs() as logs:
        await auth_service.deliver_verification_email(user)
        await auth_service.deliver_account_exists_email(user)
        await passwords_service.deliver_reset_email(user)
        await passwords_service.deliver_password_changed_email(user)
        await sign_in_codes_service.deliver_sign_in_code(user)
        await account_deletion.deliver_deletion_code(user)
        await extract.extract_from_messages(user, question.id, answer.id)
        await conversations_service.update_summary_from_messages(conversation.id, question.id, answer.id)

    assert not [e for e in logs if e["log_level"] in {"error", "critical"}], logs


async def test_memory_extraction_racing_a_deletion_stops_quietly(
    make_account: MakeAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The job read the messages, then the user was deleted while the model was answering."""

    async def fake_extract(prompt: str, schema: type[Any], system: str | None = None) -> Any:
        return extract.ExtractionResult(
            facts=[extract.ExtractedFact(user_quote="I lead Kestrel", text="Leads Kestrel", type=MemoryType.ROLE)]
        )

    async def fake_embed(text: str) -> list[float]:
        return [0.1] * 1536

    monkeypatch.setattr(extract.llm, "generate_structured", fake_extract)
    monkeypatch.setattr(extract, "embed_document", fake_embed)
    user = await make_account()
    await _delete_directly(user)

    with capture_logs() as logs:
        await extract.extract_and_save(user, "I lead Kestrel", "Noted.")

    assert not [e for e in logs if e["log_level"] in {"error", "critical"}], logs
    assert any(e["event"] == "memory_user_deleted" for e in logs)
