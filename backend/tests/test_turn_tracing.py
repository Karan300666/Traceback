"""Latency tracing: one chat_turn per question, ended when the answer is sent, with timings and
token totals, child spans per agent step, background jobs in their own traces, and no text."""

import json
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import logfire
import pytest
from logfire.testing import CaptureLogfire
from opentelemetry.sdk.trace import ReadableSpan

from app.agent.citations import AnswerCheck
from app.agent.plan import RetrievalPlan, Route, SearchStep, Source, TimeRange
from app.agent.tracing import source_of, traced
from app.core import turn_trace
from app.jobs.tasks import traced_job
from app.realtime import turn
from app.realtime.turn import QueuedAsk, run_turn

MakeUser = Callable[[], Awaitable[uuid.UUID]]

QUESTION = "When does Project Zephyr launch?"
ANSWER = "Project Zephyr launches on 3 March."

PLAN = RetrievalPlan(
    reasoning="Look in email.",
    route=Route.EXTERNAL,
    memory_query=None,
    steps=[
        SearchStep(source=Source.GMAIL, keywords=["zephyr"], status=None, person=None, time_range=TimeRange.ANY),
        SearchStep(source=Source.JIRA, keywords=["zephyr"], status=None, person=None, time_range=TimeRange.ANY),
    ],
)


class AnsweringGraph:
    """Stands in for the agent: plans, ranks two items, answers, and uses some tokens."""

    async def astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
        turn_trace.add_llm_usage(input_tokens=100, output_tokens=20, reasoning_tokens=5, cost_usd=0.001)
        yield {"planner": {"plan": PLAN}}
        turn_trace.add_embedding_tokens(30, cost_usd=0.0000006)
        yield {"rank_results": {"ranked": ["evidence 1", "evidence 2"]}}
        turn_trace.add_llm_usage(input_tokens=400, output_tokens=80, reasoning_tokens=0, cost_usd=None)
        yield {"generate_answer": {"answer": ANSWER}}
        yield {"check_citations": {"citation_check": AnswerCheck(checked=True, sentences=[])}}


def _spans(capfire: CaptureLogfire, name: str) -> list[ReadableSpan]:
    """Finished spans only (Logfire also exports a "pending" marker when a span starts)."""
    return [
        s
        for s in capfire.exporter.exported_spans
        if s.name == name and (s.attributes or {}).get("logfire.span_type") != "pending_span"
    ]


def _all_attribute_text(capfire: CaptureLogfire) -> str:
    return " ".join(str(v) for s in capfire.exporter.exported_spans for v in (s.attributes or {}).values())


async def test_ws_turn_is_its_own_trace_ended_when_the_answer_is_sent(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch, capfire: CaptureLogfire
) -> None:
    user = await make_user()
    monkeypatch.setattr(turn, "graph", AnsweringGraph())
    order: list[str] = []

    async def fake_enqueue(*args: Any) -> None:
        order.append("enqueue (turn ended)" if _spans(capfire, "chat_turn") else "enqueue (turn open)")

    monkeypatch.setattr(turn, "enqueue_turn_followups", fake_enqueue)

    async def emit(event: dict[str, Any]) -> None:
        order.append(event["type"])
        if event["type"] == "done":
            # chat_turn is exported once it has ended: it must already be gone by "done".
            assert _spans(capfire, "chat_turn"), "chat_turn still open after the answer was sent"

    # Inside a long-lived span, like the WebSocket connection span.
    with logfire.span("websocket connection") as connection:
        await run_turn(user, QueuedAsk(turn_id="t1", question=QUESTION, conversation_id=None), emit)
        connection_context = connection.get_span_context()

    assert order == ["started", "plan", "answer", "done", "enqueue (turn ended)"]
    (chat_turn,) = _spans(capfire, "chat_turn")
    attrs = dict(chat_turn.attributes or {})

    # Its own trace, linked to (not nested in) the connection span.
    assert chat_turn.parent is None
    assert connection_context is not None
    assert chat_turn.context.trace_id != connection_context.trace_id
    assert [link.context.span_id for link in chat_turn.links] == [connection_context.span_id]

    assert attrs["turn_id"] == "t1"
    assert attrs["transport"] == "websocket"
    assert uuid.UUID(str(attrs["conversation_id"]))
    assert attrs["route"] == "external"
    assert json.loads(str(attrs["planned_sources"])) == ["gmail", "jira"]  # Logfire stores lists as JSON
    assert attrs["route_decided_by"] == "planner"
    assert attrs["evidence_count"] == 2
    assert attrs["outcome"] == "answered"
    assert (attrs["input_tokens"], attrs["output_tokens"], attrs["reasoning_tokens"]) == (500, 100, 5)
    assert attrs["embedding_tokens"] == 30
    assert attrs["estimated_cost_usd"] == pytest.approx(0.0010006)  # unknown price adds nothing
    assert 0 <= int(attrs["time_to_plan_ms"]) <= int(attrs["time_to_answer_ms"])  # type: ignore[arg-type]

    text = _all_attribute_text(capfire)
    assert "Zephyr" not in text and "3 March" not in text  # no question or answer text


async def test_failed_turn_is_recorded_as_failed(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch, capfire: CaptureLogfire
) -> None:
    class FailingGraph:
        async def astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
            raise RuntimeError("agent failed")
            yield {}  # pragma: no cover

    user = await make_user()
    monkeypatch.setattr(turn, "graph", FailingGraph())

    async def emit(event: dict[str, Any]) -> None:
        pass

    await run_turn(user, QueuedAsk(turn_id="t2", question=QUESTION, conversation_id=None), emit)

    (chat_turn,) = _spans(capfire, "chat_turn")
    assert (chat_turn.attributes or {})["outcome"] == "failed"
    assert "time_to_answer_ms" not in (chat_turn.attributes or {})


def test_rate_limited_question_is_counted(capfire: CaptureLogfire) -> None:
    turn_trace.record_rate_limited("t3", "websocket", new_trace=True)

    (chat_turn,) = _spans(capfire, "chat_turn")
    assert (chat_turn.attributes or {})["outcome"] == "rate_limited"


def test_openai_rate_limit_is_classified_as_rate_limited() -> None:
    class RateLimitError(Exception):
        status_code = 429

    try:
        try:
            raise RateLimitError
        except RateLimitError as inner:
            raise ValueError("wrapped") from inner
    except ValueError as exc:
        assert turn_trace.outcome_for(exc) == "rate_limited"
    assert turn_trace.outcome_for(RuntimeError("other")) == "failed"


async def test_node_spans_are_named_after_the_node_and_fetch_source_names_its_source(
    capfire: CaptureLogfire,
) -> None:
    async def fetch(payload: Any) -> dict[str, Any]:
        return {"evidence": []}

    node = traced("fetch_source", fetch, source_of)
    with turn_trace.chat_turn("t4", "http", turn_trace.now()):
        await node({"step": PLAN.steps[0], "user_id": "u"})

    (span,) = _spans(capfire, "fetch_source")
    (chat_turn,) = _spans(capfire, "chat_turn")
    assert span.parent is not None and span.parent.span_id == chat_turn.context.span_id
    assert (span.attributes or {})["source"] == "gmail"
    assert (span.attributes or {})["result_count"] == 0


async def test_background_job_is_a_separate_trace(capfire: CaptureLogfire) -> None:
    @traced_job
    async def update_summary(conversation_id: str) -> None:
        pass

    with turn_trace.chat_turn("t5", "websocket", turn_trace.now()):
        await update_summary(conversation_id="c1")  # even when run inside a turn

    (job,) = _spans(capfire, "job {job}")
    (chat_turn,) = _spans(capfire, "chat_turn")
    assert job.parent is None
    assert job.context.trace_id != chat_turn.context.trace_id
    assert (job.attributes or {})["conversation_id"] == "c1"
