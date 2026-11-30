"""A user can run only one question at a time; a second one is rejected, never queued."""

import asyncio
import uuid
from typing import Any

import pytest

from app.api.routes import ws as ws_route
from app.realtime import session as session_module
from app.realtime.session import UserSession
from app.realtime.turn import QueuedAsk


def _ask(question: str = "q") -> QueuedAsk:
    return QueuedAsk(turn_id=uuid.uuid4().hex, question=question, conversation_id=None)


@pytest.fixture
def running(monkeypatch: pytest.MonkeyPatch) -> asyncio.Event:
    """run_turn stays 'running' until the returned event is set."""
    finish = asyncio.Event()
    started: list[str] = []

    async def fake_run_turn(user_id: uuid.UUID, item: QueuedAsk, emit: Any, background: Any = None) -> None:
        started.append(item.question)
        await finish.wait()

    monkeypatch.setattr(session_module, "run_turn", fake_run_turn)
    return finish


async def test_second_question_is_rejected_while_one_runs(running: asyncio.Event) -> None:
    session = UserSession(uuid.uuid4())

    assert session.submit(_ask("first")) is True
    assert session.busy
    assert session.submit(_ask("second")) is False

    running.set()
    assert session.worker is not None
    await asyncio.wait_for(session.worker, timeout=5)

    assert not session.busy
    assert session.submit(_ask("third")) is True  # allowed again once the answer is done
    await asyncio.wait_for(session.worker, timeout=5)


async def test_ws_replies_busy_and_does_not_queue(running: asyncio.Event) -> None:
    session = UserSession(uuid.uuid4())
    events: list[dict[str, Any]] = []

    async def capture(event: dict[str, Any]) -> None:
        events.append(event)

    session.emit = capture  # type: ignore[method-assign]
    assert session.submit(_ask("first")) is True

    await ws_route._enqueue(session, ws_route.AskMessage(type="ask", question="second"))

    assert len(events) == 1
    assert events[0]["type"] == "error"
    assert events[0]["code"] == "busy"
    assert "turn_id" in events[0]

    running.set()
    assert session.worker is not None
    await asyncio.wait_for(session.worker, timeout=5)
