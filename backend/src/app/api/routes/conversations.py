import base64
import json
import uuid
from datetime import datetime
from typing import Annotated, Any, cast

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_id
from app.db.models import Conversation, Message, MessageRole
from app.db.session import get_session
from app.schemas.conversations import (
    ConversationOut,
    ConversationPage,
    MessageOut,
    MessagePage,
    TurnMetadata,
)

log = structlog.get_logger()

router = APIRouter(prefix="/conversations", tags=["conversations"])

CurrentUser = Annotated[uuid.UUID, Depends(get_current_user_id)]
DbSession = Annotated[AsyncSession, Depends(get_session)]
Cursor = Annotated[str | None, Query(max_length=200)]

NOT_FOUND = "Conversation not found"


def _encode_cursor(created_or_updated: datetime, row_id: uuid.UUID) -> str:
    raw = json.dumps({"t": created_or_updated.isoformat(), "id": str(row_id)}).encode()
    return base64.urlsafe_b64encode(raw).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        when = datetime.fromisoformat(data["t"])
        row_id = uuid.UUID(data["id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor") from exc
    if when.tzinfo is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor")
    return when, row_id


async def _owned_conversation_exists(
    session: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> bool:
    stmt = select(Conversation.id).where(
        Conversation.id == conversation_id, Conversation.user_id == user_id
    )
    return (await session.execute(stmt)).scalar_one_or_none() is not None


def _message_out(message: Message) -> MessageOut:
    meta = None
    if message.role == MessageRole.ASSISTANT and message.meta is not None:
        meta = TurnMetadata.model_validate(message.meta)
    return MessageOut(
        id=message.id,
        role=message.role,
        content=message.content,
        created_at=message.created_at,
        metadata=meta,
    )


@router.get("", response_model=ConversationPage)
async def list_conversations(
    user_id: CurrentUser,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Cursor = None,
) -> ConversationPage:
    """Newest activity first."""
    stmt = select(Conversation).where(Conversation.user_id == user_id)
    if cursor:
        last_time, last_id = _decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                Conversation.updated_at < last_time,
                and_(Conversation.updated_at == last_time, Conversation.id < last_id),
            )
        )
    stmt = stmt.order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(limit + 1)

    rows = list((await session.execute(stmt)).scalars().all())
    page = rows[:limit]
    next_cursor = (
        _encode_cursor(page[-1].updated_at, page[-1].id) if len(rows) > limit else None
    )
    return ConversationPage(
        items=[
            ConversationOut(
                id=c.id,
                title=c.title,
                summary=c.summary,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in page
        ],
        next_cursor=next_cursor,
    )


@router.get("/{conversation_id}/messages", response_model=MessagePage)
async def list_messages(
    conversation_id: uuid.UUID,
    user_id: CurrentUser,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Cursor = None,
) -> MessagePage:
    """Oldest first. Another user's conversation is indistinguishable from a missing one."""
    if not await _owned_conversation_exists(session, user_id, conversation_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)

    # The join repeats the ownership filter, so this query is safe on its own.
    stmt = (
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.conversation_id == conversation_id, Conversation.user_id == user_id)
    )
    if cursor:
        last_time, last_id = _decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                Message.created_at > last_time,
                and_(Message.created_at == last_time, Message.id > last_id),
            )
        )
    stmt = stmt.order_by(Message.created_at.asc(), Message.id.asc()).limit(limit + 1)

    rows = list((await session.execute(stmt)).scalars().all())
    page = rows[:limit]
    next_cursor = (
        _encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    )
    return MessagePage(items=[_message_out(m) for m in page], next_cursor=next_cursor)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    user_id: CurrentUser,
    session: DbSession,
) -> Response:
    """Messages go with it (ON DELETE CASCADE). The user's memories are kept."""
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            delete(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user_id
            )
        ),
    )
    await session.commit()
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    log.info("conversation_deleted", conversation_id=str(conversation_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
