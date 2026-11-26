import secrets
import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.security import InvalidTokenError, verify_access_token
from app.services.revocation import is_access_revoked

_bearer = HTTPBearer(auto_error=False)
_internal_key = APIKeyHeader(name="X-Internal-Key", auto_error=False)
_CHALLENGE = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    session_id: uuid.UUID | None


async def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers=_CHALLENGE)
    try:
        claims = verify_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid or expired token", headers=_CHALLENGE
        ) from exc
    if claims.session_id is not None and await is_access_revoked(claims.session_id):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session has ended", headers=_CHALLENGE)
    return Principal(user_id=claims.user_id, session_id=claims.session_id)


async def get_current_user_id(
    principal: Annotated[Principal, Depends(get_current_principal)],
) -> uuid.UUID:
    return principal.user_id


async def require_internal_key(key: Annotated[str | None, Depends(_internal_key)]) -> None:
    expected = get_settings().internal_api_key.get_secret_value()
    if key is None or not secrets.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid internal key")