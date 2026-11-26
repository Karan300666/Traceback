import hashlib
import secrets
import uuid

from app.core.config import get_settings
from app.core.redis import get_redis, pop_key


def _key(ticket: str) -> str:
    return f"ws_ticket:{hashlib.sha256(ticket.encode()).hexdigest()}"


async def issue_ticket(user_id: uuid.UUID) -> str:
    ticket = secrets.token_urlsafe(32)
    await get_redis().set(
        _key(ticket), str(user_id), ex=get_settings().ws_ticket_ttl_seconds
    )
    return ticket


async def redeem_ticket(ticket: str) -> uuid.UUID | None:
    raw = await pop_key(_key(ticket))
    if raw is None:
        return None
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None