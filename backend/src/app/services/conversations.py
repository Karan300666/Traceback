import uuid
from pathlib import Path

import structlog
from sqlalchemy import func, select, update

from app.db.models import Conversation, Message, MessageRole
from app.db.session import SessionLocal
from app.services import llm

log = structlog.get_logger()

RECENT_MESSAGES = 4

SUMMARIZER_PROMPT = (
    Path(__file__).resolve().parents[1] / "agent" / "prompts" / "summarizer.md"
).read_text(encoding="utf-8")


async def create_conversation(user_id: uuid.UUID) -> uuid.UUID:
    async with SessionLocal() as session:
        conversation = Conversation(user_id=user_id)
        session.add(conversation)
        await session.commit()
        return conversation.id


async def conversation_exists(user_id: uuid.UUID, conversation_id: uuid.UUID) -> bool:
    async with SessionLocal() as session:
        stmt = select(Conversation.id).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
        return (await session.execute(stmt)).scalar_one_or_none() is not None


async def add_message(
    conversation_id: uuid.UUID, role: MessageRole, content: str
) -> uuid.UUID:
    async with SessionLocal() as session:
        message = Message(conversation_id=conversation_id, role=role, content=content)
        session.add(message)
        await session.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(updated_at=func.now())
        )
        await session.commit()
        return message.id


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
    try:
        summary = (await llm.generate(prompt, system=SUMMARIZER_PROMPT)).strip()
    except Exception:
        log.exception("summary_update_failed")
        return
    if not summary:
        return

    async with SessionLocal() as session:
        await session.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(summary=summary)
        )
        await session.commit()
    log.info("summary_updated")