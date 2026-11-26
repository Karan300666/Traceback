import uuid
from typing import Annotated

from fastapi import Depends

from app.api.deps import get_current_user_id
from app.core import ratelimit


async def limit_chat(user_id: Annotated[uuid.UUID, Depends(get_current_user_id)]) -> None:
    await ratelimit.enforce(
        (ratelimit.CHAT_PER_MINUTE, str(user_id)),
        (ratelimit.CHAT_PER_DAY, str(user_id)),
    )


async def limit_memory_delete(
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
) -> None:
    await ratelimit.enforce((ratelimit.MEMORY_DELETE, str(user_id)))