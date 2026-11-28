import hashlib
import uuid

from pydantic import BaseModel

from app.core.redis import get_redis
from app.db.models import Provider

STATE_TTL_SECONDS = 600

# Read and delete in one step, so a state value can only be used once.
_POP = """
local v = redis.call('GET', KEYS[1])
if v then redis.call('DEL', KEYS[1]) end
return v
"""


class OAuthState(BaseModel):
    user_id: uuid.UUID
    provider: Provider
    # PKCE verifier for providers that use PKCE (Google). Notion's OAuth has none.
    code_verifier: str | None


def _key(state: str) -> str:
    return f"oauth_state:{hashlib.sha256(state.encode()).hexdigest()}"


async def save_state(
    state: str, user_id: uuid.UUID, provider: Provider, code_verifier: str | None
) -> None:
    payload = OAuthState(
        user_id=user_id, provider=provider, code_verifier=code_verifier
    ).model_dump_json()
    await get_redis().set(_key(state), payload, ex=STATE_TTL_SECONDS)


async def pop_state(state: str) -> OAuthState | None:
    raw = await get_redis().eval(_POP, 1, _key(state))
    if not raw:
        return None
    try:
        return OAuthState.model_validate_json(raw)
    except ValueError:
        return None