import uuid
from typing import Annotated

from fastapi import Depends, HTTPException

from app.api.deps import get_current_user_id
from app.core import ratelimit, turn_trace


async def limit_chat(user_id: Annotated[uuid.UUID, Depends(get_current_user_id)]) -> None:
    try:
        await ratelimit.enforce(
            (ratelimit.CHAT_PER_MINUTE, str(user_id)),
            (ratelimit.CHAT_PER_DAY, str(user_id)),
        )
    except HTTPException as exc:
        if exc.status_code == 429:  # still counted as a chat_turn, with outcome rate_limited
            turn_trace.record_rate_limited(uuid.uuid4().hex, "http")
        raise


async def limit_memory_delete(
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
) -> None:
    await ratelimit.enforce((ratelimit.MEMORY_DELETE, str(user_id)))