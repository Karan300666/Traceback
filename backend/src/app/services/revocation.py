import uuid
from collections.abc import Sequence

import structlog
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.redis import get_redis

log = structlog.get_logger()


def _key(session_id: uuid.UUID) -> str:
    return f"revoked_sid:{session_id}"


def _ttl_seconds() -> int:
    # Only needed until every access token issued for the session has expired.
    return get_settings().access_token_ttl_minutes * 60 + 60


async def revoke_access(session_ids: Sequence[uuid.UUID]) -> None:
    if not session_ids:
        return
    try:
        pipe = get_redis().pipeline(transaction=False)
        for session_id in session_ids:
            pipe.set(_key(session_id), "1", ex=_ttl_seconds())
        await pipe.execute()
    except (RedisError, OSError):
        log.error("revocation_denylist_unavailable", count=len(session_ids))


async def is_access_revoked(session_id: uuid.UUID) -> bool:
    try:
        return bool(await get_redis().exists(_key(session_id)))
    except (RedisError, OSError):
        # Fail open: the refresh token is still revoked in the database,
        # so the session ends within one access-token lifetime at most.
        log.error("revocation_check_unavailable")
        return False