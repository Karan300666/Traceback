"""A failed run removes its unanswered question, so a retry does not duplicate it."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.api.limits import limit_chat
from app.api.routes import chat as chat_route
from app.core.config import get_settings
from app.db.models import Conversation, Message, MessageRole
from app.db.session import SessionLocal
from app.main import app
from app.realtime import turn
from app.realtime.turn import QueuedAsk, run_turn
from app.services.conversations import remove_unanswered_question

MakeUser = Callable[[], Awaitable[uuid.UUID]]
SignIn = Callable[[uuid.UUID], None]

BASE_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


class FailingGraph:
    """Stands in for the LangGraph agent and fails the run."""

    async def ainvoke(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("agent failed")

    async def astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
        raise RuntimeError("agent failed")
        yield {}  # pragma: no cover  (makes this an async generator)


async def _conversation_with(
    user_id: uuid.UUID, roles: list[MessageRole]
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    async with SessionLocal() as session:
        conversation = Conversation(user_id=user_id, title="Earlier question")
        session.add(conversation)
        await session.flush()
        rows = [
            Message(
                conversation_id=conversation.id,
                role=role,
                content=f"message {i}",
                created_at=BASE_TIME + timedelta(seconds=i),
            )
            for i, role in enumerate(roles)
        ]
        session.add_all(rows)
        await session.commit()
    return conversation.id, [m.id for m in rows]


async def _message_ids(conversation_id: uuid.UUID) -> list[uuid.UUID]:
    async with SessionLocal() as session:
        stmt = (
            select(Message.id)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at, Message.id)
        )
        return list((await session.execute(stmt)).scalars().all())


# ---------- WebSocket path ----------


async def test_ws_failure_removes_question_in_new_conversation(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user()
    monkeypatch.setattr(turn, "graph", FailingGraph())
    events: list[dict[str, Any]] = []

    async def emit(event: dict[str, Any]) -> None:
        events.append(event)

    await run_turn(user, QueuedAsk(turn_id="t1", question="Will this fail?", conversation_id=None), emit)

    assert [e["type"] for e in events] == ["started", "error"]
    assert events[1] == {"type": "error", "turn_id": "t1", "code": "run_failed"}
    conversation_id = uuid.UUID(events[0]["conversation_id"])
    assert await _message_ids(conversation_id) == []


async def test_ws_failure_keeps_earlier_answered_questions(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user()
    conversation_id, earlier = await _conversation_with(
        user, [MessageRole.USER, MessageRole.ASSISTANT]
    )
    monkeypatch.setattr(turn, "graph", FailingGraph())

    async def emit(event: dict[str, Any]) -> None:
        pass

    await run_turn(
        user, QueuedAsk(turn_id="t2", question="Follow-up", conversation_id=conversation_id), emit
    )

    assert await _message_ids(conversation_id) == earlier


# ---------- HTTP path ----------


async def test_http_failure_removes_question(
    client: httpx.AsyncClient,
    make_user: MakeUser,
    sign_in: SignIn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = await make_user()
    conversation_id, earlier = await _conversation_with(
        user, [MessageRole.USER, MessageRole.ASSISTANT]
    )
    sign_in(user)
    monkeypatch.setattr(chat_route, "graph", FailingGraph())
    app.dependency_overrides[limit_chat] = lambda: None
    try:
        with pytest.raises(RuntimeError, match="agent failed"):
            await client.post(
                "/chat", json={"question": "Follow-up", "conversation_id": str(conversation_id)}
            )
    finally:
        app.dependency_overrides.pop(limit_chat, None)

    assert await _message_ids(conversation_id) == earlier


# ---------- the cleanup rule itself ----------


async def test_never_removes_a_question_that_has_an_answer(make_user: MakeUser) -> None:
    user = await make_user()
    conversation_id, (question, answer) = await _conversation_with(
        user, [MessageRole.USER, MessageRole.ASSISTANT]
    )

    assert await remove_unanswered_question(user, conversation_id, question) is False
    assert await _message_ids(conversation_id) == [question, answer]


async def test_never_removes_assistant_messages(make_user: MakeUser) -> None:
    user = await make_user()
    conversation_id, ids = await _conversation_with(
        user, [MessageRole.USER, MessageRole.ASSISTANT]
    )

    assert await remove_unanswered_question(user, conversation_id, ids[1]) is False
    assert await _message_ids(conversation_id) == ids


async def test_never_removes_another_users_question(make_user: MakeUser) -> None:
    owner, stranger = await make_user(), await make_user()
    conversation_id, ids = await _conversation_with(owner, [MessageRole.USER])

    assert await remove_unanswered_question(stranger, conversation_id, ids[0]) is False
    assert await remove_unanswered_question(owner, conversation_id, ids[0]) is True
    assert await _message_ids(conversation_id) == []


# ---------- a stuck run times out instead of blocking the user's queue ----------


class HangingGraph:
    async def astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
        await asyncio.sleep(3600)
        yield {}  # pragma: no cover


async def test_ws_stuck_run_times_out_and_removes_question(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user()
    monkeypatch.setattr(turn, "graph", HangingGraph())
    monkeypatch.setattr(get_settings(), "turn_timeout_seconds", 0.5)
    events: list[dict[str, Any]] = []

    async def emit(event: dict[str, Any]) -> None:
        events.append(event)

    await asyncio.wait_for(
        run_turn(user, QueuedAsk(turn_id="t3", question="Stuck?", conversation_id=None), emit),
        timeout=30,
    )

    assert [e["type"] for e in events] == ["started", "error"]
    assert events[1]["code"] == "run_failed"
    assert await _message_ids(uuid.UUID(events[0]["conversation_id"])) == []
