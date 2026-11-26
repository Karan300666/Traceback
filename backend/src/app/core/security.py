import asyncio
import hashlib
import secrets
import time
import uuid
import hmac

import bcrypt
from authlib.jose import JsonWebToken

from app.core.config import get_settings

from dataclasses import dataclass

_jwt = JsonWebToken(["HS256"])


class InvalidTokenError(Exception):
    pass


def _hash_sync(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _verify_sync(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hash_sync, password)


async def verify_password(password: str, password_hash: str) -> bool:
    return await asyncio.to_thread(_verify_sync, password, password_hash)


# Checked when an email is unknown, so response time doesn't reveal which emails exist.
DUMMY_HASH = _hash_sync("timing-equalizer")


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_verification_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID | None


def verify_access_token(token: str) -> AccessClaims:
    secret = get_settings().auth_secret.get_secret_value()
    try:
        claims = _jwt.decode(
            token,
            secret,
            claims_options={"sub": {"essential": True}, "exp": {"essential": True}},
        )
        claims.validate()
        sid = claims.get("sid")
        return AccessClaims(
            user_id=uuid.UUID(str(claims["sub"])),
            session_id=uuid.UUID(str(sid)) if sid else None,
        )
    except Exception as exc:  # any parse, signature, expiry or claim failure
        raise InvalidTokenError from exc


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> tuple[str, int]:
    settings = get_settings()
    ttl = settings.access_token_ttl_minutes * 60
    now = int(time.time())
    claims = {
        "sub": str(user_id),
        "sid": str(session_id),
        "iat": now,
        "exp": now + ttl,
    }
    token = _jwt.encode({"alg": "HS256"}, claims, settings.auth_secret.get_secret_value())
    return token.decode(), ttl


def new_verification_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(user_id: uuid.UUID, code: str, purpose: str = "email-code") -> str:
    """Keyed hash, so a leaked database does not allow offline guessing of 6-digit codes."""
    key = get_settings().auth_secret.get_secret_value().encode()
    return hmac.new(key, f"{purpose}:{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def codes_match(stored_hash: str | None, user_id: uuid.UUID, code: str, purpose: str = "email-code") -> bool:
    return stored_hash is not None and hmac.compare_digest(stored_hash, hash_code(user_id, code, purpose))