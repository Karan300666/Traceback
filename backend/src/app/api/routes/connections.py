import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from redis.exceptions import RedisError

from app.api.deps import get_current_user_id
from app.core import ratelimit
from app.db.models import Connection, Provider
from app.schemas.connections import CompleteConnectRequest, ConnectionOut, StartOut
from app.services import connections

router = APIRouter(prefix="/connections", tags=["connections"])

CurrentUser = Annotated[uuid.UUID, Depends(get_current_user_id)]


def _require_connectable(provider: Provider) -> None:
    if provider not in connections.CONNECTABLE:
        raise HTTPException(404, "unsupported_provider")


def _out(conn: Connection) -> ConnectionOut:
    return ConnectionOut(
        provider=conn.provider, status=conn.status, account=conn.account_label, connected_at=conn.created_at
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


@router.get("", response_model=list[ConnectionOut])
async def list_my_connections(user_id: CurrentUser) -> list[ConnectionOut]:
    return [_out(c) for c in await connections.list_connections(user_id)]


@router.delete("/{provider}", status_code=204)
async def disconnect_provider(provider: Provider, user_id: CurrentUser) -> Response:
    if not await connections.disconnect(user_id, provider):
        raise HTTPException(404, "Connection not found")
    return Response(status_code=204)