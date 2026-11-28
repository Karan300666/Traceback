import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from redis.exceptions import RedisError

from app.api.deps import get_current_user_id
from app.core import ratelimit
from app.db.models import Connection, Provider
from app.schemas.connections import (
    ChooseSiteRequest,
    CompleteConnectRequest,
    ConnectionOut,
    SiteOut,
    StartOut,
)
from app.services import connections

router = APIRouter(prefix="/connections", tags=["connections"])

CurrentUser = Annotated[uuid.UUID, Depends(get_current_user_id)]


def _require_connectable(provider: Provider) -> None:
    if provider not in connections.CONNECTABLE:
        raise HTTPException(404, "unsupported_provider")


def _out(conn: Connection) -> ConnectionOut:
    site = (
        SiteOut(id=conn.site_id, name=conn.site_name or conn.site_url, url=conn.site_url)
        if conn.site_id and conn.site_url
        else None
    )
    return ConnectionOut(
        provider=conn.provider,
        status=conn.status,
        account=conn.account_label,
        connected_at=conn.created_at,
        site=site,
    )


@router.post("/{provider}/start", response_model=StartOut)
async def start_connection(provider: Provider, user_id: CurrentUser) -> StartOut:
    _require_connectable(provider)
    await ratelimit.enforce((ratelimit.CONNECT, str(user_id)))
    try:
        url = await connections.start_connect(user_id, provider)
    except connections.ProviderNotConfigured as exc:
        raise HTTPException(503, "not_configured") from exc
    except (RedisError, OSError) as exc:
        raise HTTPException(503, "unavailable") from exc
    return StartOut(authorization_url=url)


@router.post("/{provider}/complete", response_model=ConnectionOut)
async def complete_connection(
    provider: Provider, body: CompleteConnectRequest, user_id: CurrentUser
) -> ConnectionOut:
    _require_connectable(provider)
    await ratelimit.enforce((ratelimit.CONNECT, str(user_id)))
    try:
        conn = await connections.complete_connect(user_id, provider, body.code, body.state)
    except connections.ProviderNotConfigured as exc:
        raise HTTPException(503, "not_configured") from exc
    except connections.ConnectFlowError as exc:
        raise HTTPException(400, exc.reason) from exc
    return _out(conn)


# ---------- Jira site choice (only the caller's own connection is ever read or changed) ----------


def _site_errors(exc: Exception) -> HTTPException:
    if isinstance(exc, connections.NotConnected):
        return HTTPException(404, "Connection not found")
    if isinstance(exc, connections.NeedsReconnect):
        return HTTPException(409, "needs_reconnect")
    if isinstance(exc, connections.ConnectFlowError):
        return HTTPException(400, exc.reason)
    return HTTPException(503, "unavailable")


@router.get("/jira/sites", response_model=list[SiteOut])
async def list_jira_sites(user_id: CurrentUser) -> list[SiteOut]:
    await ratelimit.enforce((ratelimit.CONNECT, str(user_id)))
    try:
        sites = await connections.list_jira_sites(user_id)
    except (connections.NotConnected, connections.NeedsReconnect,
            connections.TokenRefreshFailed, httpx.HTTPError) as exc:
        raise _site_errors(exc) from exc
    return [SiteOut(id=s.id, name=s.name, url=s.url) for s in sites]


@router.put("/jira/site", response_model=ConnectionOut)
async def choose_jira_site(body: ChooseSiteRequest, user_id: CurrentUser) -> ConnectionOut:
    await ratelimit.enforce((ratelimit.CONNECT, str(user_id)))
    try:
        conn = await connections.choose_jira_site(user_id, body.site_id)
    except (connections.NotConnected, connections.NeedsReconnect, connections.ConnectFlowError,
            connections.TokenRefreshFailed, httpx.HTTPError) as exc:
        raise _site_errors(exc) from exc
    return _out(conn)


@router.get("", response_model=list[ConnectionOut])
async def list_my_connections(user_id: CurrentUser) -> list[ConnectionOut]:
    return [_out(c) for c in await connections.list_connections(user_id)]


@router.delete("/{provider}", status_code=204)
async def disconnect_provider(provider: Provider, user_id: CurrentUser) -> Response:
    if not await connections.disconnect(user_id, provider):
        raise HTTPException(404, "Connection not found")
    return Response(status_code=204)