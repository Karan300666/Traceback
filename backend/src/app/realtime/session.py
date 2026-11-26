import asyncio
import uuid
from collections import deque
from typing import Any

from fastapi import WebSocket

from app.realtime.turn import QueuedAsk, run_turn

MAX_WAITING = 1
CLOSE_REPLACED = 4001


class UserSession:
    def __init__(self, user_id: uuid.UUID) -> None:
        self.user_id = user_id
        self.ws: WebSocket | None = None
        self.queue: deque[QueuedAsk] = deque()
        self.worker: asyncio.Task[None] | None = None
        self._send_lock = asyncio.Lock()

    @property
    def busy(self) -> bool:
        return self.worker is not None

    def has_room(self) -> bool:
        return not self.busy or len(self.queue) < MAX_WAITING

    async def emit(self, event: dict[str, Any]) -> None:
        ws = self.ws
        if ws is None:
            return  # nobody is listening, but the run still goes on
        try:
            async with self._send_lock:
                await ws.send_json(event)
        except Exception:
            if self.ws is ws:
                self.ws = None

    def submit(self, item: QueuedAsk) -> int | None:
        """0 = starts now, 1 = waiting, None = the queue is full."""
        if not self.busy:
            self.worker = asyncio.create_task(self._drain(item))
            return 0
        if len(self.queue) >= MAX_WAITING:
            return None
        self.queue.append(item)
        return len(self.queue)

    async def _drain(self, first: QueuedAsk) -> None:
        try:
            item = first
            while True:
                await run_turn(self.user_id, item, self.emit)
                if not self.queue:
                    break
                item = self.queue.popleft()
        finally:
            self.worker = None
            _cleanup(self)


_sessions: dict[uuid.UUID, UserSession] = {}


def _cleanup(session: UserSession) -> None:
    if session.ws is None and not session.busy and _sessions.get(session.user_id) is session:
        del _sessions[session.user_id]


async def attach(user_id: uuid.UUID, ws: WebSocket) -> UserSession:
    session = _sessions.get(user_id)
    if session is None:
        session = UserSession(user_id)
        _sessions[user_id] = session
    old = session.ws
    session.ws = ws
    if old is not None and old is not ws:
        try:
            await old.close(code=CLOSE_REPLACED)
        except Exception:  # noqa: S110
            pass
    return session


def detach(session: UserSession, ws: WebSocket) -> None:
    if session.ws is ws:
        session.ws = None
    _cleanup(session)