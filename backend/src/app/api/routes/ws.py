import asyncio
import uuid
from typing import Annotated, Any, Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, ValidationError
from redis.exceptions import RedisError

from app.api.deps import get_current_user_id
from app.core import ratelimit, turn_trace
from app.core.config import get_settings
from app.realtime.session import UserSession, attach, detach
from app.realtime.turn import QueuedAsk
from app.services.ws_tickets import issue_ticket, redeem_ticket

log = structlog.get_logger()

router = APIRouter(tags=["realtime"])

CLOSE_IDLE = 4002


class TicketOut(BaseModel):
    ticket: str
    expires_in: int


class AskMessage(BaseModel):
    type: Literal["ask"]
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None


@router.post("/ws/ticket", response_model=TicketOut)
async def create_ticket(
    
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
) -> TicketOut:
    try:
        await ratelimit.enforce((ratelimit.WS_TICKET, str(user_id)))
        ticket = await issue_ticket(user_id)
    except (RedisError, OSError) as exc:
        raise HTTPException(503, "Temporarily unavailable") from exc
    return TicketOut(ticket=ticket, expires_in=get_settings().ws_ticket_ttl_seconds)


def _origin_allowed(websocket: WebSocket) -> bool:
    origin = websocket.headers.get("origin")
    return origin is not None and origin == get_settings().frontend_origin


async def _safe_close(websocket: WebSocket, code: int) -> None:
    try:
        await websocket.close(code=code)
    except Exception:  # noqa: BLE001, S110 - best effort: the socket may already be gone, in any way
        pass


async def _enqueue(session: UserSession, ask: AskMessage) -> None:
    received_at = turn_trace.now()  # the reply time starts here, before the rate-limit check
    turn_id = uuid.uuid4().hex
    # One question at a time per user: reject, do not queue, while another is running.
    if session.busy:
        await session.emit({"type": "error", "turn_id": turn_id, "code": "busy"})
        return

    uid = str(session.user_id)
    try:
        await ratelimit.enforce(
            (ratelimit.CHAT_PER_MINUTE, uid), (ratelimit.CHAT_PER_DAY, uid)
        )
    except HTTPException as exc:
        retry_after = int((exc.headers or {}).get("Retry-After", "1"))
        turn_trace.record_rate_limited(turn_id, "websocket", new_trace=True)
        await session.emit(
            {
                "type": "error",
                "turn_id": turn_id,
                "code": "rate_limited",
                "retry_after": retry_after,
            }
        )
        return

    started = session.submit(
        QueuedAsk(
            turn_id=turn_id,
            question=ask.question,
            conversation_id=ask.conversation_id,
            received_at=received_at,
        )
    )
    if not started:  # another question started while the rate limit was checked
        await session.emit({"type": "error", "turn_id": turn_id, "code": "busy"})


async def _handle_message(session: UserSession, message: Any) -> None:
    kind = message.get("type") if isinstance(message, dict) else None
    if kind == "ping":
        await session.emit({"type": "pong"})
    elif kind == "ask":
        try:
            ask = AskMessage.model_validate(message)
        except ValidationError:
            await session.emit({"type": "error", "code": "bad_message"})
            return
        await _enqueue(session, ask)
    else:
        await session.emit({"type": "error", "code": "unknown_message_type"})


@router.websocket("/ws/chat")
async def chat_socket(websocket: WebSocket) -> None:
    if not _origin_allowed(websocket):
        await _safe_close(websocket, 1008)
        return

    ticket = websocket.query_params.get("ticket")
    try:
        user_id = await redeem_ticket(ticket) if ticket else None
    except (RedisError, OSError):
        log.error("ws_ticket_unavailable")
        await _safe_close(websocket, 1011)
        return
    if user_id is None:
        await _safe_close(websocket, 1008)
        return

    await websocket.accept()
    session = await attach(user_id, websocket)
    idle = get_settings().ws_idle_timeout_seconds
    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_json(), timeout=idle)
            except TimeoutError:
                await _safe_close(websocket, CLOSE_IDLE)
                break
            except (ValueError, KeyError):
                await session.emit({"type": "error", "code": "bad_message"})
                continue
            await _handle_message(session, message)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        detach(session, websocket)