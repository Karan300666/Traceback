import asyncio
import uuid
from collections.abc import Coroutine
from typing import Any

from fastapi import WebSocket

from app.realtime.turn import QueuedAsk, run_turn

CLOSE_REPLACED = 4001

# Work that runs after an answer was sent (follow-up citation check, "done", job enqueue).
# Kept here so the tasks are not garbage-collected; not counted as "busy".
_after_answer_tasks: set[asyncio.Task[None]] = set()


def _spawn_after_answer(work: Coroutine[Any, Any, None]) -> None:
    task = asyncio.create_task(work)
    _after_answer_tasks.add(task)
    task.add_done_callback(_after_answer_tasks.discard)


class UserSession:
    def __init__(self, user_id: uuid.UUID) -> None:
        self.user_id = user_id
        self.ws: WebSocket | None = None
        self.worker: asyncio.Task[None] | None = None
        self._send_lock = asyncio.Lock()

    @property
    def busy(self) -> bool:
        return self.worker is not None

    async def emit(self, event: dict[str, Any]) -> None:
        ws = self.ws
        if ws is None:
            return  # nobody is listening, but the run still goes on
        try:
            async with self._send_lock:
                await ws.send_json(event)
        # noqa: a failed send (closed, reset, disconnected: several exception types) must never
        # stop the running turn; the socket is dropped and the next one gets later events.
        except Exception:  # noqa: BLE001
            if self.ws is ws:
                self.ws = None

    def submit(self, item: QueuedAsk) -> bool:
        """Start the question now. False if one is already running: one at a time per user."""
        if self.busy:
            return False
        self.worker = asyncio.create_task(self._run(item))
        return True

    async def _run(self, item: QueuedAsk) -> None:
        try:
            # Busy only until the answer is sent: the follow-up check runs on its own.
            await run_turn(self.user_id, item, self.emit, _spawn_after_answer)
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
        except Exception:  # noqa: BLE001, S110 - best effort: the old socket may already be gone
            pass
    return session


def detach(session: UserSession, ws: WebSocket) -> None:
    if session.ws is ws:
        session.ws = None
    _cleanup(session)