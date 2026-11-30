import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import structlog
from sqlalchemy import delete, select, text, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import aliased

from app.db.models import Conversation, Message, MessageRole
from app.db.session import SessionLocal, SingleStatementSession
from app.services import llm

log = structlog.get_logger()

RECENT_MESSAGES = 4
TITLE_MAX_CHARS = 80

SUMMARIZER_PROMPT = (
    Path(__file__).resolve().parents[1] / "agent" / "prompts" / "summarizer.md"
).read_text(encoding="utf-8")


def make_title(question: str) -> str | None:
    """Title from the first question: whitespace collapsed, trimmed, at most 80 characters.

    Migration 0009 backfills old conversations with the same rule in SQL.
    """
    title = " ".join(question.split())[:TITLE_MAX_CHARS].rstrip()
    return title or None


async def create_conversation(user_id: uuid.UUID, title: str | None = None) -> uuid.UUID:
    async with SessionLocal() as session:
        conversation = Conversation(user_id=user_id, title=title)
        session.add(conversation)
        await session.commit()
        return conversation.id


async def conversation_exists(user_id: uuid.UUID, conversation_id: uuid.UUID) -> bool:
    async with SessionLocal() as session:
        stmt = select(Conversation.id).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
        return (await session.execute(stmt)).scalar_one_or_none() is not None


# One statement: insert the message and touch the conversation (atomic, one round trip).
_ADD_MESSAGE = text("""
WITH msg AS (
    INSERT INTO messages (id, conversation_id, role, content, metadata)
    VALUES (:message_id, :conversation_id, :role, :content, CAST(:meta AS jsonb))
), touched AS (
    UPDATE conversations SET updated_at = now() WHERE id = :conversation_id
)
SELECT 1
""")


async def add_message(
    conversation_id: uuid.UUID,
    role: MessageRole,
    content: str,
    meta: dict[str, Any] | None = None,
) -> uuid.UUID:
    message_id = uuid.uuid4()
    async with SingleStatementSession() as session:
        await session.execute(
            _ADD_MESSAGE,
            {
                "message_id": message_id,
                "conversation_id": conversation_id,
                "role": role.value,
                "content": content,
                "meta": json.dumps(meta) if meta is not None else None,
            },
        )
    return message_id


# The final citation marks replace the instant ones (one statement, one round trip).
_UPDATE_CHECK = text("""
UPDATE messages SET metadata = jsonb_set(metadata, '{check}', CAST(:check AS jsonb))
WHERE id = :message_id AND conversation_id = :conversation_id AND role = 'assistant'
  AND metadata IS NOT NULL
""")


async def update_message_check(
    conversation_id: uuid.UUID, message_id: uuid.UUID, check: dict[str, Any]
) -> None:
    async with SingleStatementSession() as session:
        await session.execute(
            _UPDATE_CHECK,
            {"message_id": message_id, "conversation_id": conversation_id, "check": json.dumps(check)},
        )


@dataclass(frozen=True)
class TurnStart:
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    summary: str | None
    recent_messages: list[dict[str, str]]  # oldest first, without the new question
    connected: list[str]  # connected sources, sorted
    previous_route: str | None  # route of the last answer in the conversation


# Everything a turn needs before the agent runs, in ONE statement (one round trip to the
# database instead of about 18): data-modifying CTEs always run to completion, and all parts
# see the same snapshot, so the recent messages never include the question being inserted.
_START_NEW = text("""
WITH conv AS (
    INSERT INTO conversations (id, user_id, title) VALUES (:conversation_id, :user_id, :title)
    RETURNING id
), msg AS (
    INSERT INTO messages (id, conversation_id, role, content)
    SELECT :message_id, id, 'user', :content FROM conv
    RETURNING id
)
SELECT (SELECT count(*) FROM msg) AS inserted,
       NULL::text AS summary,
       '[]'::json AS recent,
       NULL::text AS previous_route,
       ARRAY(SELECT DISTINCT provider::text FROM connections WHERE user_id = :user_id) AS connected
""")

# Only the user's own conversation matches `conv`; for anyone else nothing is inserted.
_START_EXISTING = text("""
WITH conv AS (
    SELECT id, summary FROM conversations WHERE id = :conversation_id AND user_id = :user_id
), msg AS (
    INSERT INTO messages (id, conversation_id, role, content)
    SELECT :message_id, id, 'user', :content FROM conv
    RETURNING id
), touched AS (
    UPDATE conversations SET updated_at = now() WHERE id IN (SELECT id FROM conv)
)
SELECT (SELECT count(*) FROM msg) AS inserted,
       (SELECT summary FROM conv) AS summary,
       (SELECT coalesce(json_agg(json_build_object('role', r.role, 'content', r.content)
                                 ORDER BY r.created_at), '[]'::json)
          FROM (SELECT role, content, created_at FROM messages
                 WHERE conversation_id IN (SELECT id FROM conv)
                 ORDER BY created_at DESC LIMIT :recent) AS r) AS recent,
       (SELECT m.metadata ->> 'route' FROM messages AS m
         WHERE m.conversation_id IN (SELECT id FROM conv) AND m.role = 'assistant'
         ORDER BY m.created_at DESC LIMIT 1) AS previous_route,
       ARRAY(SELECT DISTINCT provider::text FROM connections WHERE user_id = :user_id) AS connected
""")


async def start_turn(
    user_id: uuid.UUID, conversation_id: uuid.UUID | None, question: str
) -> TurnStart | None:
    """Create the conversation (or check it is the user's), save the question, and load the
    thread context and connected sources. None when the conversation is not the user's."""
    message_id = uuid.uuid4()
    params: dict[str, Any] = {"user_id": user_id, "message_id": message_id, "content": question}
    if conversation_id is None:
        conversation_id = uuid.uuid4()
        statement = _START_NEW
        params["title"] = make_title(question)
    else:
        statement = _START_EXISTING
        params["recent"] = RECENT_MESSAGES
    params["conversation_id"] = conversation_id

    async with SingleStatementSession() as session:
        row = (await session.execute(statement, params)).one()
    if row.inserted != 1:
        return None
    recent = row.recent if isinstance(row.recent, list) else json.loads(row.recent or "[]")
    return TurnStart(
        conversation_id=conversation_id,
        user_message_id=message_id,
        summary=row.summary,
        recent_messages=[{"role": str(m["role"]), "content": str(m["content"])} for m in recent],
        connected=sorted(set(row.connected or [])),
        previous_route=row.previous_route,
    )


async def remove_unanswered_question(
    user_id: uuid.UUID, conversation_id: uuid.UUID, message_id: uuid.UUID
) -> bool:
    """Delete a turn's user message after the run failed, so a retry leaves no duplicate.

    Only deletes a user message in the user's own conversation that has no assistant
    message at or after it. If anything has been answered since, it is kept.
    """
    answer = aliased(Message)
    owned = select(Conversation.id).where(
        Conversation.id == conversation_id, Conversation.user_id == user_id
    )
    has_answer = (
        select(answer.id)
        .where(
            answer.conversation_id == Message.conversation_id,
            answer.role == MessageRole.ASSISTANT,
            answer.created_at >= Message.created_at,
        )
        .exists()
    )
    async with SessionLocal() as session:
        result = cast(
            "CursorResult[Any]",
            await session.execute(
                delete(Message).where(
                    Message.id == message_id,
                    Message.conversation_id == conversation_id,
                    Message.conversation_id.in_(owned),
                    Message.role == MessageRole.USER,
                    ~has_answer,
                )
            ),
        )
        await session.commit()
    removed = result.rowcount > 0
    log.info(
        "unanswered_question_removed" if removed else "unanswered_question_kept",
        conversation_id=str(conversation_id),
        message_id=str(message_id),
    )
    return removed


async def load_thread_context(
    conversation_id: uuid.UUID, exclude_message_id: uuid.UUID
) -> tuple[str | None, list[dict[str, str]]]:
    async with SessionLocal() as session:
        summary = (
            await session.execute(
                select(Conversation.summary).where(Conversation.id == conversation_id)
            )
        ).scalar_one_or_none()
        stmt = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.id != exclude_message_id,
            )
            .order_by(Message.created_at.desc())
            .limit(RECENT_MESSAGES)
        )
        rows = (await session.execute(stmt)).scalars().all()
    recent = [{"role": m.role.value, "content": m.content} for m in reversed(rows)]
    return summary, recent


async def update_summary(conversation_id: uuid.UUID, question: str, answer: str) -> None:
    async with SessionLocal() as session:
        current = (
            await session.execute(
                select(Conversation.summary).where(Conversation.id == conversation_id)
            )
        ).scalar_one_or_none()

    prompt = (
        f"<current_summary>\n{current or '(none)'}\n</current_summary>\n\n"
        f"<new_user_message>\n{question}\n</new_user_message>\n\n"
        f"<new_assistant_answer>\n{answer}\n</new_assistant_answer>"
    )
    summary = (await llm.generate(prompt, system=SUMMARIZER_PROMPT)).strip()  # errors are retried by the queue
    if not summary:
        return

    async with SessionLocal() as session:
        await session.execute(
            update(Conversation).where(Conversation.id == conversation_id).values(summary=summary)
        )
        await session.commit()
    log.info("summary_updated")


async def update_summary_from_messages(
    conversation_id: uuid.UUID, user_message_id: uuid.UUID, assistant_message_id: uuid.UUID
) -> None:
    async with SessionLocal() as session:
        rows = (
            await session.execute(
                select(Message.id, Message.content).where(
                    Message.conversation_id == conversation_id,
                    Message.id.in_([user_message_id, assistant_message_id]),
                )
            )
        ).all()
    texts = {row.id: row.content for row in rows}
    question, answer = texts.get(user_message_id), texts.get(assistant_message_id)
    if question is None or answer is None:
        log.warning("summary_source_missing")
        return
    await update_summary(conversation_id, question, answer)