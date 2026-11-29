"""Short-lived cache of search results, per user and source (Redis).

A follow-up that plans the same search (same source, keywords, status, person and time
range) within SEARCH_CACHE_TTL_SECONDS reuses the results instead of calling Gmail, Notion or
Jira again.

- Never shared between users: the user id is in the key and in the keyed hash of the query.
- No query text in Redis keys: the query part is an HMAC (keyed with AUTH_SECRET), so a key
  cannot be reversed by hashing guesses.
- Values (email and page text) are encrypted with ENCRYPTION_KEYS, like stored tokens.
- Connecting, disconnecting or changing the Jira site purges that user's entries for the source.
- Any Redis or decryption error is logged (no content) and treated as a miss: the cache can
  never break a search.
"""

import hashlib
import hmac
import json
import uuid

import structlog
from pydantic import TypeAdapter

from app.agent.evidence import Evidence
from app.agent.plan import SearchStep
from app.core.config import get_settings
from app.core.crypto import decrypt, encrypt
from app.core.redis import get_redis

log = structlog.get_logger()

_ITEMS = TypeAdapter(list[Evidence])
PREFIX = "search"


def normalized_query(step: SearchStep) -> str:
    """The parts of a step that decide its results, in a stable form."""
    def clean(value: str | None) -> str:
        return " ".join((value or "").lower().split())

    keywords = sorted({clean(k) for k in step.keywords if clean(k)})
    return json.dumps(
        {
            "source": step.source.value,
            "keywords": keywords,
            "status": clean(step.status),
            "person": clean(step.person),
            "time_range": step.time_range.value,
        },
        sort_keys=True,
    )


def cache_key(user_id: uuid.UUID | str, step: SearchStep) -> str:
    secret = get_settings().auth_secret.get_secret_value().encode()
    message = f"{user_id}\n{normalized_query(step)}".encode()
    digest = hmac.new(secret, message, hashlib.sha256).hexdigest()[:40]
    return f"{PREFIX}:{user_id}:{step.source.value}:{digest}"


async def get(user_id: uuid.UUID | str, step: SearchStep) -> list[Evidence] | None:
    if get_settings().search_cache_ttl_seconds <= 0:
        return None
    try:
        raw = await get_redis().get(cache_key(user_id, step))
        if raw is None:
            return None
        return _ITEMS.validate_json(decrypt(str(raw)))
    except Exception as exc:  # noqa: BLE001 - a broken cache must never break the search
        log.warning("search_cache_read_failed", source=step.source.value, error=type(exc).__name__)
        return None


async def put(user_id: uuid.UUID | str, step: SearchStep, items: list[Evidence]) -> None:
    ttl = get_settings().search_cache_ttl_seconds
    if ttl <= 0:
        return
    try:
        value = encrypt(_ITEMS.dump_json(items).decode())
        await get_redis().set(cache_key(user_id, step), value, ex=ttl)
    except Exception as exc:  # noqa: BLE001
        log.warning("search_cache_write_failed", source=step.source.value, error=type(exc).__name__)


async def purge(user_id: uuid.UUID | str, source: str | None = None) -> int:
    """Delete the user's cached results (for one source, or all). Returns how many."""
    pattern = f"{PREFIX}:{user_id}:{source or '*'}:*"
    deleted = 0
    try:
        redis = get_redis()
        keys = [key async for key in redis.scan_iter(match=pattern, count=200)]
        if keys:
            deleted = int(await redis.delete(*keys))
    except Exception as exc:  # noqa: BLE001 - entries expire on their own within the TTL
        log.warning("search_cache_purge_failed", error=type(exc).__name__)
    return deleted
