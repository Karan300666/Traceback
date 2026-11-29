"""start_turn: everything a turn needs before the agent, in one statement, scoped to the user."""

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.crypto import encrypt
from app.db.models import (
    Connection,
    ConnectionStatus,
    Conversation,
    Message,
    MessageRole,
    Provider,
)
from app.db.session import SessionLocal
from app.services.conversations import RECENT_MESSAGES, add_message, start_turn

MakeUser = Callable[[], Awaitable[uuid.UUID]]
BASE_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


async def _connect(user_id: uuid.UUID, provider: Provider) -> None:
    async with SessionLocal() as session:
        session.add(Connection(
            user_id=user_id, provider=provider, status=ConnectionStatus.ACTIVE, account_label="x",
            access_token_enc=encrypt("a"), refresh_token_enc=encrypt("r"),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ))
        await session.commit()


async def _conversation(user_id: uuid.UUID, messages: int, summary: str | None = None) -> uuid.UUID:
    async with SessionLocal() as session:
        conversation = Conversation(user_id=user_id, title="t", summary=summary, updated_at=BASE_TIME)
        session.add(conversation)
        await session.flush()
        for i in range(messages):
            session.add(Message(
                conversation_id=conversation.id,
                role=MessageRole.USER if i % 2 == 0 else MessageRole.ASSISTANT,
                content=f"m{i}",
                created_at=BASE_TIME + timedelta(minutes=i),
            ))
        await session.commit()
        return conversation.id


async def _messages(conversation_id: uuid.UUID) -> list[Message]:
    async with SessionLocal() as session:
        rows = await session.execute(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at)
        )
        return list(rows.scalars().all())


async def _conversation_row(conversation_id: uuid.UUID) -> Conversation | None:
    async with SessionLocal() as session:
        return await session.get(Conversation, conversation_id)


async def test_new_conversation_is_created_with_the_question(make_user: MakeUser) -> None:
    user = await make_user()
    await _connect(user, Provider.NOTION)
    await _connect(user, Provider.GMAIL)

    start = await start_turn(user, None, "  When does   the launch happen?  ")

    assert start is not None
    conversation = await _conversation_row(start.conversation_id)
    assert conversation is not None and conversation.user_id == user
    assert conversation.title == "When does the launch happen?"
    (message,) = await _messages(start.conversation_id)
    assert (message.id, message.role, message.meta) == (start.user_message_id, MessageRole.USER, None)
    assert message.content == "  When does   the launch happen?  "
    assert (start.summary, start.recent_messages) == (None, [])
    assert start.connected == ["gmail", "notion"]


async def test_existing_conversation_returns_its_context_without_the_new_question(make_user: MakeUser) -> None:
    user = await make_user()
    conversation_id = await _conversation(user, messages=6, summary="earlier talk")

    start = await start_turn(user, conversation_id, "next question")

    assert start is not None and start.conversation_id == conversation_id
    assert start.summary == "earlier talk"
    # The last RECENT_MESSAGES before the question, oldest first.
    assert [m["content"] for m in start.recent_messages] == [f"m{i}" for i in range(6 - RECENT_MESSAGES, 6)]
    assert [m["role"] for m in start.recent_messages] == ["user", "assistant", "user", "assistant"]
    assert start.connected == []
    messages = await _messages(conversation_id)
    assert messages[-1].id == start.user_message_id and messages[-1].content == "next question"
    conversation = await _conversation_row(conversation_id)
    assert conversation is not None and conversation.updated_at > BASE_TIME


async def test_another_users_conversation_is_not_found_and_untouched(make_user: MakeUser) -> None:
    owner, intruder = await make_user(), await make_user()
    await _connect(owner, Provider.JIRA)
    conversation_id = await _conversation(owner, messages=2, summary="private")

    assert await start_turn(intruder, conversation_id, "let me in") is None

    assert [m.content for m in await _messages(conversation_id)] == ["m0", "m1"]
    conversation = await _conversation_row(conversation_id)
    assert conversation is not None and conversation.updated_at == BASE_TIME


async def test_unknown_conversation_is_not_found(make_user: MakeUser) -> None:
    user = await make_user()
    assert await start_turn(user, uuid.uuid4(), "hello?") is None


async def test_connected_sources_are_only_the_users_own(make_user: MakeUser) -> None:
    user, other = await make_user(), await make_user()
    await _connect(other, Provider.GMAIL)
    await _connect(user, Provider.JIRA)

    start = await start_turn(user, None, "q")

    assert start is not None and start.connected == ["jira"]


async def test_add_message_saves_metadata_and_touches_the_conversation(make_user: MakeUser) -> None:
    user = await make_user()
    conversation_id = await _conversation(user, messages=0)

    message_id = await add_message(conversation_id, MessageRole.ASSISTANT, "answer", {"route": "memory"})

    (message,) = await _messages(conversation_id)
    assert (message.id, message.role, message.content) == (message_id, MessageRole.ASSISTANT, "answer")
    assert message.meta == {"route": "memory"}
    conversation = await _conversation_row(conversation_id)
    assert conversation is not None and conversation.updated_at > BASE_TIME


async def test_previous_route_is_the_last_answers_route(make_user: MakeUser) -> None:
    user = await make_user()
    conversation_id = await _conversation(user, messages=0)
    await add_message(conversation_id, MessageRole.ASSISTANT, "older", {"route": "no_retrieval"})
    await add_message(conversation_id, MessageRole.USER, "q")
    await add_message(conversation_id, MessageRole.ASSISTANT, "newer", {"route": "external"})

    start = await start_turn(user, conversation_id, "and last week?")

    assert start is not None and start.previous_route == "external"
    fresh = await start_turn(user, None, "first question")
    assert fresh is not None and fresh.previous_route is None
