import asyncio
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import structlog
from authlib.common.security import generate_token
from authlib.integrations.httpx_client import AsyncOAuth2Client
from redis.exceptions import RedisError
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.crypto import DecryptionError, decrypt, encrypt
from app.core.redis import get_redis
from app.db.models import Connection, ConnectionStatus, Provider
from app.db.session import SessionLocal
from app.services.oauth_state import pop_state, save_state

log = structlog.get_logger()

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"

NOTION_AUTH_URL = "https://api.notion.com/v1/oauth/authorize"
NOTION_TOKEN_URL = "https://api.notion.com/v1/oauth/token"
NOTION_REVOKE_URL = "https://api.notion.com/v1/oauth/revoke"
NOTION_VERSION = "2026-03-11"

CONNECTABLE = (Provider.GMAIL, Provider.NOTION)

REFRESH_MARGIN = timedelta(minutes=2)
LOCK_TTL_SECONDS = 30
LOCK_WAIT_SECONDS = 10
HTTP_TIMEOUT = 15.0

_RELEASE_LOCK = """
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) else return 0 end
"""


class NotConnected(Exception):
    pass


class NeedsReconnect(Exception):
    pass


class TokenRefreshFailed(Exception):
    pass


class ProviderNotConfigured(Exception):
    pass


class ConnectFlowError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _RefreshRejected(Exception):
    """The provider says the refresh token is no longer valid."""


@dataclass(frozen=True)
class TokenGrant:
    access_token: str
    refresh_token: str | None
    expires_at: datetime | None
    account_label: str | None = None
    scopes: str | None = None


def _expiry(expires_in: object) -> datetime | None:
    if isinstance(expires_in, int | float) and expires_in > 0:
        return datetime.now(UTC) + timedelta(seconds=int(expires_in))
    return None


# ---------- provider credentials ----------


def _google_client() -> AsyncOAuth2Client:
    s = get_settings()
    return AsyncOAuth2Client(
        client_id=s.google_client_id,
        client_secret=s.google_client_secret.get_secret_value(),
        scope=GMAIL_SCOPE,
        redirect_uri=s.google_redirect_uri,
        code_challenge_method="S256",
    )


def _notion_credentials() -> tuple[str, str]:
    s = get_settings()
    if not s.notion_client_id or s.notion_client_secret is None:
        raise ProviderNotConfigured
    return s.notion_client_id, s.notion_client_secret.get_secret_value()


# ---------- starting a connection ----------


async def start_connect(user_id: uuid.UUID, provider: Provider) -> str:
    settings = get_settings()
    if provider == Provider.GMAIL:
        verifier = generate_token(48)
        async with _google_client() as client:
            url, state = client.create_authorization_url(
                GOOGLE_AUTH_URL, code_verifier=verifier, access_type="offline", prompt="consent"
            )
        await save_state(state, user_id, provider, verifier)
        return str(url)

    if provider == Provider.NOTION:
        client_id, _ = _notion_credentials()
        state = secrets.token_urlsafe(32)
        await save_state(state, user_id, provider, None)
        query = urlencode(
            {
                "client_id": client_id,
                "response_type": "code",
                "owner": "user",
                "redirect_uri": settings.notion_redirect_uri,
                "state": state,
            }
        )
        return f"{NOTION_AUTH_URL}?{query}"

    raise ConnectFlowError("unsupported_provider")


# ---------- finishing a connection ----------


async def _exchange_gmail(code: str, verifier: str | None) -> TokenGrant:
    if verifier is None:
        raise ConnectFlowError("invalid_state")
    try:
        async with _google_client() as client:
            token = await client.fetch_token(
                GOOGLE_TOKEN_URL,
                grant_type="authorization_code",
                code=code,
                code_verifier=verifier,
                redirect_uri=get_settings().google_redirect_uri,
            )
    except Exception as exc:
        log.warning("gmail_token_exchange_failed", error=type(exc).__name__)
        raise ConnectFlowError("token_exchange_failed") from exc

    granted = str(token.get("scope", "")).split()
    if GMAIL_SCOPE not in granted:
        raise ConnectFlowError("missing_scope")
    if not token.get("refresh_token"):
        raise ConnectFlowError("no_refresh_token")

    access_token = str(token["access_token"])
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            profile = await client.get(GMAIL_PROFILE_URL, headers={"Authorization": f"Bearer {access_token}"})
            profile.raise_for_status()
        account = str(profile.json()["emailAddress"])
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise ConnectFlowError("profile_failed") from exc

    return TokenGrant(
        access_token=access_token,
        refresh_token=str(token["refresh_token"]),
        expires_at=_expiry(token.get("expires_in", 3600)),
        account_label=account,
        scopes=" ".join(granted),
    )


async def _exchange_notion(code: str) -> TokenGrant:
    client_id, secret = _notion_credentials()
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            response = await client.post(
                NOTION_TOKEN_URL,
                auth=(client_id, secret),
                headers={"Notion-Version": NOTION_VERSION},
                json={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": get_settings().notion_redirect_uri,
                },
            )
    except httpx.HTTPError as exc:
        raise ConnectFlowError("token_exchange_failed") from exc
    if response.status_code != 200:
        log.warning("notion_token_exchange_failed", status=response.status_code)
        raise ConnectFlowError("token_exchange_failed")

    data: dict[str, Any] = response.json()
    refresh = data.get("refresh_token")
    return TokenGrant(
        access_token=str(data["access_token"]),
        refresh_token=str(refresh) if refresh else None,
        expires_at=_expiry(data.get("expires_in")),
        account_label=str(data.get("workspace_name") or "Notion workspace"),
    )


async def _store(user_id: uuid.UUID, provider: Provider, grant: TokenGrant) -> Connection:
    async with SessionLocal() as session:
        row = (
            await session.execute(
                select(Connection).where(Connection.user_id == user_id, Connection.provider == provider)
            )
        ).scalar_one_or_none()
        if row is None:
            row = Connection(user_id=user_id, provider=provider)
            session.add(row)
        row.status = ConnectionStatus.ACTIVE
        row.account_label = grant.account_label
        row.access_token_enc = encrypt(grant.access_token)
        row.refresh_token_enc = encrypt(grant.refresh_token) if grant.refresh_token else None
        row.expires_at = grant.expires_at
        row.scopes = grant.scopes
        await session.commit()
        await session.refresh(row)
        return row


async def complete_connect(user_id: uuid.UUID, provider: Provider, code: str, state: str) -> Connection:
    try:
        saved = await pop_state(state)
    except (RedisError, OSError) as exc:
        raise ConnectFlowError("unavailable") from exc
    # The flow must be finished by the same user who started it.
    if saved is None or saved.provider != provider or saved.user_id != user_id:
        raise ConnectFlowError("invalid_state")

    if provider == Provider.GMAIL:
        grant = await _exchange_gmail(code, saved.code_verifier)
    elif provider == Provider.NOTION:
        grant = await _exchange_notion(code)
    else:
        raise ConnectFlowError("unsupported_provider")

    connection = await _store(user_id, provider, grant)
    log.info("source_connected", provider=provider.value)
    return connection


# ---------- refreshing ----------


async def _refresh_grant(provider: Provider, refresh_token: str) -> TokenGrant:
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            if provider == Provider.GMAIL:
                s = get_settings()
                response = await client.post(
                    GOOGLE_TOKEN_URL,
                    data={
                        "client_id": s.google_client_id,
                        "client_secret": s.google_client_secret.get_secret_value(),
                        "refresh_token": refresh_token,
                        "grant_type": "refresh_token",
                    },
                )
            elif provider == Provider.NOTION:
                client_id, secret = _notion_credentials()
                response = await client.post(
                    NOTION_TOKEN_URL,
                    auth=(client_id, secret),
                    headers={"Notion-Version": NOTION_VERSION},
                    json={"grant_type": "refresh_token", "refresh_token": refresh_token},
                )
            else:
                raise TokenRefreshFailed
    except httpx.HTTPError as exc:
        raise TokenRefreshFailed from exc

    if response.status_code in (400, 401):
        raise _RefreshRejected
    if response.status_code != 200:
        log.warning("token_refresh_rejected", provider=provider.value, status=response.status_code)
        raise TokenRefreshFailed

    data: dict[str, Any] = response.json()
    rotated = data.get("refresh_token")
    return TokenGrant(
        access_token=str(data["access_token"]),
        refresh_token=str(rotated) if rotated else None,
        expires_at=_expiry(data.get("expires_in")),
    )


async def _load(user_id: uuid.UUID, provider: Provider) -> Connection | None:
    async with SessionLocal() as session:
        return (
            await session.execute(
                select(Connection).where(Connection.user_id == user_id, Connection.provider == provider)
            )
        ).scalar_one_or_none()


async def _load_by_id(connection_id: uuid.UUID) -> Connection | None:
    async with SessionLocal() as session:
        return await session.get(Connection, connection_id)


def _is_expiring(conn: Connection) -> bool:
    # Providers that do not report an expiry are refreshed only when they reject a token.
    return conn.expires_at is not None and conn.expires_at - datetime.now(UTC) <= REFRESH_MARGIN


def _needs_refresh(conn: Connection, failed_token: str | None) -> bool:
    if failed_token is not None:
        return decrypt(conn.access_token_enc) == failed_token  # not refreshed by someone else yet
    return _is_expiring(conn)


async def _mark_needs_reconnect(connection_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        conn = await session.get(Connection, connection_id)
        if conn is not None:
            conn.status = ConnectionStatus.NEEDS_RECONNECT
            await session.commit()
    log.warning("connection_needs_reconnect")


async def _refresh(connection_id: uuid.UUID, failed_token: str | None) -> str:
    conn = await _load_by_id(connection_id)
    if conn is None:
        raise NotConnected
    if conn.status != ConnectionStatus.ACTIVE:
        raise NeedsReconnect
    if not _needs_refresh(conn, failed_token):
        return decrypt(conn.access_token_enc)
    if conn.refresh_token_enc is None:
        await _mark_needs_reconnect(connection_id)
        raise NeedsReconnect

    try:
        grant = await _refresh_grant(conn.provider, decrypt(conn.refresh_token_enc))
    except _RefreshRejected as exc:
        await _mark_needs_reconnect(connection_id)
        raise NeedsReconnect from exc

    async with SessionLocal() as session:
        row = await session.get(Connection, connection_id)
        if row is None:
            raise NotConnected
        row.access_token_enc = encrypt(grant.access_token)
        row.expires_at = grant.expires_at
        if grant.refresh_token:  # providers that rotate refresh tokens send a new one
            row.refresh_token_enc = encrypt(grant.refresh_token)
        await session.commit()
    log.info("token_refreshed", provider=conn.provider.value)
    return grant.access_token


async def _release_lock(key: str, value: str) -> None:
    try:
        await get_redis().eval(_RELEASE_LOCK, 1, key, value)
    except (RedisError, OSError):
        log.error("refresh_lock_release_failed")


async def _refresh_locked(connection_id: uuid.UUID, failed_token: str | None) -> str:
    key = f"lock:refresh:{connection_id}"
    value = secrets.token_hex(8)
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        try:
            acquired = await get_redis().set(key, value, nx=True, ex=LOCK_TTL_SECONDS)
        except (RedisError, OSError):
            log.error("refresh_lock_unavailable")
            return await _refresh(connection_id, failed_token)
        if acquired:
            try:
                return await _refresh(connection_id, failed_token)
            finally:
                await _release_lock(key, value)

        # Another request is refreshing: wait, then use its result.
        await asyncio.sleep(0.25)
        conn = await _load_by_id(connection_id)
        if conn is None:
            raise NotConnected
        if conn.status != ConnectionStatus.ACTIVE:
            raise NeedsReconnect
        if not _needs_refresh(conn, failed_token):
            return decrypt(conn.access_token_enc)
        if time.monotonic() > deadline:
            raise TokenRefreshFailed


async def get_valid_access_token(user_id: uuid.UUID, provider: Provider) -> str:
    conn = await _load(user_id, provider)
    if conn is None:
        raise NotConnected
    if conn.status != ConnectionStatus.ACTIVE:
        raise NeedsReconnect
    if not _is_expiring(conn):
        return decrypt(conn.access_token_enc)
    return await _refresh_locked(conn.id, None)


async def refresh_after_unauthorized(user_id: uuid.UUID, provider: Provider, failed_token: str) -> str:
    """The provider rejected `failed_token`: refresh once (or use a token someone else just got)."""
    conn = await _load(user_id, provider)
    if conn is None:
        raise NotConnected
    return await _refresh_locked(conn.id, failed_token)


# ---------- listing and disconnecting ----------


async def list_connections(user_id: uuid.UUID) -> list[Connection]:
    async with SessionLocal() as session:
        rows = await session.execute(
            select(Connection).where(Connection.user_id == user_id).order_by(Connection.created_at)
        )
        return list(rows.scalars().all())


async def connected_sources(user_id: uuid.UUID) -> list[str]:
    return sorted({c.provider.value for c in await list_connections(user_id)})


async def _revoke_at_provider(conn: Connection) -> None:
    try:
        token = decrypt(conn.refresh_token_enc or conn.access_token_enc)
        if conn.provider == Provider.NOTION:
            token = decrypt(conn.access_token_enc)
    except DecryptionError:
        return
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            if conn.provider == Provider.GMAIL:
                response = await client.post(GOOGLE_REVOKE_URL, data={"token": token})
            elif conn.provider == Provider.NOTION:
                client_id, secret = _notion_credentials()
                response = await client.post(
                    NOTION_REVOKE_URL,
                    auth=(client_id, secret),
                    headers={"Notion-Version": NOTION_VERSION},
                    json={"token": token},
                )
            else:
                return
        if response.status_code != 200:
            log.warning("provider_revoke_rejected", provider=conn.provider.value, status=response.status_code)
    except (httpx.HTTPError, ProviderNotConfigured):
        log.warning("provider_revoke_failed", provider=conn.provider.value)


async def disconnect(user_id: uuid.UUID, provider: Provider) -> bool:
    conn = await _load(user_id, provider)
    if conn is None:
        return False
    await _revoke_at_provider(conn)  # best effort: always remove our copy
    async with SessionLocal() as session:
        await session.execute(delete(Connection).where(Connection.id == conn.id))
        await session.commit()
    log.info("connection_deleted", provider=provider.value)
    return True