import uuid
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_id
from app.api.limits import limit_memory_delete
from app.db.models import Memory
from app.db.session import get_session

router = APIRouter(prefix="/memories", tags=["memories"])


class DeleteAllResponse(BaseModel):
    deleted: int


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(limit_memory_delete)])
async def delete_memory(
    memory_id: uuid.UUID,
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            delete(Memory).where(Memory.id == memory_id, Memory.user_id == user_id)
        ),
    )
    await session.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Memory not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", response_model=DeleteAllResponse, dependencies=[Depends(limit_memory_delete)])
async def delete_all_memories(
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DeleteAllResponse:
    result = cast(
        "CursorResult[Any]",
        await session.execute(delete(Memory).where(Memory.user_id == user_id)),
    )
    await session.commit()
    return DeleteAllResponse(deleted=result.rowcount)