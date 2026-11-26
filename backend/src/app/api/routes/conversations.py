import base64
import json
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_id
from app.db.models import Conversation
from app.db.session import get_session

router = APIRouter(prefix="/conversations", tags=["conversations"])


class ConversationOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    summary: str | None


class ConversationPage(BaseModel):
    items: list[ConversationOut]
    next_cursor: str | None


def _encode_cursor(updated_at: datetime, conversation_id: uuid.UUID) -> str:
    raw = json.dumps({"t": updated_at.isoformat(), "id": str(conversation_id)}).encode()
    return base64.urlsafe_b64encode(raw).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return datetime.fromisoformat(data["t"]), uuid.UUID(data["id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(400, "Invalid cursor") from exc


@router.get("", response_model=ConversationPage)
async def list_conversations(
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> ConversationPage:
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
                id=c.id, created_at=c.created_at, updated_at=c.updated_at, summary=c.summary
            )
            for c in page
        ],
        next_cursor=next_cursor,
    )