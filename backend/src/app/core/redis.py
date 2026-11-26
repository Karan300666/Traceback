from redis.asyncio import Redis

from app.core.config import get_settings

_client: Redis | None = None


def get_redis() -> Redis:
    global _client
    if _client is None:
        _client = Redis.from_url(
            get_settings().redis_url.get_secret_value(),
            decode_responses=True,
            socket_timeout=2,
            socket_connect_timeout=2,
        )
    return _client


# Read and delete in one step, so a value can only be used once.
_POP = """
local v = redis.call('GET', KEYS[1])
if v then redis.call('DEL', KEYS[1]) end
return v
"""


async def pop_key(key: str) -> str | None:
    raw = await get_redis().eval(_POP, 1, key)
    return str(raw) if raw else None