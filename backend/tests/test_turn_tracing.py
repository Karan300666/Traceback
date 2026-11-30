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
from sqlalchemy import select

from app.agent.citations import AnswerCheck, CitationIssue, SentenceCheck, quick_check
from app.agent.evidence import Evidence
from app.agent.plan import RetrievalPlan, Route, SearchStep, Source, TimeRange
from app.agent.tracing import source_of, traced
from app.core import turn_trace
from app.db.models import Message, MessageRole
from app.db.session import SessionLocal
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


class StreamingGraph:
    """Plans, then streams the answer in pieces (custom events), like the real agent."""

    def __init__(self, pieces: list[str], fail_after: int | None = None) -> None:
        self.pieces, self.fail_after = pieces, fail_after

    async def astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        assert kwargs.get("stream_mode") == ["updates", "custom"]
        yield ("updates", {"route_question": {"plan": PLAN, "plan_source": "planner"}})
        for i, piece in enumerate(self.pieces):
            if self.fail_after is not None and i == self.fail_after:
                raise RuntimeError("model stopped")
            yield ("custom", {"answer_delta": piece})
        yield ("updates", {"generate_answer": {"answer": "".join(self.pieces)}})
        yield ("updates", {"check_citations": {"citation_check": AnswerCheck(checked=True, sentences=[])}})


async def test_streamed_answer_events_come_before_the_answer_and_add_up_to_it(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch, capfire: CaptureLogfire
) -> None:
    user = await make_user()
    pieces = ["Project ", "Zephyr ", "launches ", "on 3 March."]
    monkeypatch.setattr(turn, "graph", StreamingGraph(pieces))
    monkeypatch.setattr(turn, "DELTA_INTERVAL", 0.0)  # send every piece

    async def no_followups(*args: Any) -> None:
        pass

    monkeypatch.setattr(turn, "enqueue_turn_followups", no_followups)
    events: list[dict[str, Any]] = []

    async def emit(event: dict[str, Any]) -> None:
        events.append(event)

    await run_turn(user, QueuedAsk(turn_id="t6", question=QUESTION, conversation_id=None), emit)

    types = [e["type"] for e in events]
    assert types == ["started", "plan", "answer_delta", "answer_delta", "answer_delta", "answer_delta", "answer", "done"]
    assert "".join(e["text"] for e in events if e["type"] == "answer_delta") == ANSWER
    assert all(e["turn_id"] == "t6" for e in events)
    answer = next(e for e in events if e["type"] == "answer")
    assert answer["answer"] == ANSWER  # the full answer event is unchanged

    (chat_turn,) = _spans(capfire, "chat_turn")
    attrs = dict(chat_turn.attributes or {})
    assert 0 <= int(attrs["time_to_first_token_ms"]) <= int(attrs["time_to_answer_ms"])  # type: ignore[arg-type]
    assert "Zephyr" not in _all_attribute_text(capfire)


async def test_answer_pieces_are_combined_between_sends(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user()
    monkeypatch.setattr(turn, "graph", StreamingGraph(["a", "b", "c", "d"]))
    monkeypatch.setattr(turn, "DELTA_INTERVAL", 60.0)  # nothing but the first piece goes out early

    async def no_followups(*args: Any) -> None:
        pass

    monkeypatch.setattr(turn, "enqueue_turn_followups", no_followups)
    events: list[dict[str, Any]] = []

    async def emit(event: dict[str, Any]) -> None:
        events.append(event)

    await run_turn(user, QueuedAsk(turn_id="t7", question=QUESTION, conversation_id=None), emit)

    deltas = [e["text"] for e in events if e["type"] == "answer_delta"]
    assert deltas == ["a", "bcd"]  # the first at once, the rest flushed before "answer"
    assert [e["type"] for e in events][-2:] == ["answer", "done"]


async def test_failure_after_streaming_started_sends_an_error_and_no_answer(
    make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user()
    monkeypatch.setattr(turn, "graph", StreamingGraph(["Project ", "Zephyr ", "launches"], fail_after=2))
    monkeypatch.setattr(turn, "DELTA_INTERVAL", 0.0)
    events: list[dict[str, Any]] = []

    async def emit(event: dict[str, Any]) -> None:
        events.append(event)

    await run_turn(user, QueuedAsk(turn_id="t8", question=QUESTION, conversation_id=None), emit)

    assert [e["type"] for e in events] == ["started", "plan", "answer_delta", "answer_delta", "error"]
    assert events[-1]["code"] == "run_failed"  # the client drops the partial text


# ---------- the follow-up citation check after the answer ----------

LAUNCH = Evidence(ref="gmail:1", source=Source.GMAIL, title="Launch", snippet="Friday", url="https://mail.google.com/1",
                  author=None, timestamp=None, cite_id="GMAIL-1")
SENTENCE = "Project Zephyr launches on 3 March [GMAIL-1]."


class PendingCheckGraph:
    """Answers with a cited sentence, so the instant check leaves work for the follow-up."""

    async def astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        yield ("updates", {"route_question": {"plan": PLAN, "plan_source": "planner"}})
        yield ("updates", {"rank_results": {"ranked": [LAUNCH], "evidence_vectors": {"GMAIL-1": [1.0, 0.0]}}})
        yield ("updates", {"generate_answer": {"answer": SENTENCE}})
        yield ("updates", {"check_citations": {"citation_check": quick_check([SENTENCE], [LAUNCH], [])}})


WEAK_CHECK = AnswerCheck(
    checked=True, pending=False,
    sentences=[SentenceCheck(text=SENTENCE, verified=False, issues=[CitationIssue.WEAK])],
)


@pytest.fixture
def pending_turn(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The agent and the follow-up check replaced; returns the order of events and jobs."""
    order: list[str] = []
    monkeypatch.setattr(turn, "graph", PendingCheckGraph())

    async def fake_final(quick: AnswerCheck, ranked: Any, memories: Any, vectors: Any) -> AnswerCheck:
        assert quick.pending and vectors == {"GMAIL-1": [1.0, 0.0]}
        return WEAK_CHECK

    async def fake_enqueue(*args: Any) -> None:
        order.append("enqueue")

    monkeypatch.setattr(turn.citations, "final_check", fake_final)
    monkeypatch.setattr(turn, "enqueue_turn_followups", fake_enqueue)
    return order


async def _saved_check(conversation_id: str) -> dict[str, Any]:
    async with SessionLocal() as session:
        meta = (await session.execute(
            select(Message.meta).where(Message.conversation_id == uuid.UUID(conversation_id),
                                       Message.role == MessageRole.ASSISTANT)
        )).scalar_one()
    return dict(meta["check"])


async def test_check_update_follows_the_answer_and_replaces_the_saved_marks(
    make_user: MakeUser, pending_turn: list[str], capfire: CaptureLogfire
) -> None:
    user = await make_user()
    events: list[dict[str, Any]] = []

    async def emit(event: dict[str, Any]) -> None:
        events.append(event)
        pending_turn.append(event["type"])

    await run_turn(user, QueuedAsk(turn_id="t9", question=QUESTION, conversation_id=None), emit)

    assert pending_turn == ["started", "plan", "answer", "check_update", "done", "enqueue"]
    answer = next(e for e in events if e["type"] == "answer")
    update = next(e for e in events if e["type"] == "check_update")
    assert answer["check"]["pending"] is True  # instant marks, more to come
    assert update["message_id"] == answer["message_id"] and update["turn_id"] == "t9"
    assert update["check"] == WEAK_CHECK.model_dump(mode="json")
    assert await _saved_check(answer["conversation_id"]) == WEAK_CHECK.model_dump(mode="json")

    # The follow-up is its own trace, linked to the turn, and not part of the reply time.
    (chat_turn,) = _spans(capfire, "chat_turn")
    (followup,) = _spans(capfire, "citation_check_followup")
    assert followup.context.trace_id != chat_turn.context.trace_id
    assert [link.context.span_id for link in followup.links] == [chat_turn.context.span_id]
    assert "Zephyr" not in _all_attribute_text(capfire)


async def test_the_next_question_need_not_wait_for_the_follow_up(
    make_user: MakeUser, pending_turn: list[str]
) -> None:
    user = await make_user()
    later: list[Any] = []

    async def emit(event: dict[str, Any]) -> None:
        pending_turn.append(event["type"])

    await run_turn(user, QueuedAsk(turn_id="t10", question=QUESTION, conversation_id=None), emit, later.append)

    assert pending_turn == ["started", "plan", "answer"]  # run_turn returned: the user is free
    await later[0]
    assert pending_turn[3:] == ["check_update", "done", "enqueue"]


async def test_failed_follow_up_sends_the_instant_marks_as_unchecked(
    make_user: MakeUser, pending_turn: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args: Any) -> AnswerCheck:
        raise RuntimeError("embeddings down")

    monkeypatch.setattr(turn.citations, "final_check", broken)
    user = await make_user()
    events: list[dict[str, Any]] = []

    async def emit(event: dict[str, Any]) -> None:
        events.append(event)

    await run_turn(user, QueuedAsk(turn_id="t11", question=QUESTION, conversation_id=None), emit)

    update = next(e for e in events if e["type"] == "check_update")
    assert update["check"]["checked"] is False and update["check"]["pending"] is False
    assert [e["type"] for e in events][-2:] == ["check_update", "done"]
