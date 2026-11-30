import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

import structlog

from app.agent import citations
from app.agent.citations import AnswerCheck
from app.agent.evidence import Evidence
from app.agent.graph import graph
from app.agent.plan import RetrievalPlan
from app.core import turn_trace
from app.core.config import get_settings
from app.db.models import MessageRole
from app.jobs.enqueue import enqueue_turn_followups
from app.schemas.conversations import TurnMetadata
from app.services import conversations

log = structlog.get_logger()

Emit = Callable[[dict[str, Any]], Awaitable[None]]
_KEEP = ("plan", "answer", "citation_check", "sources", "ranked", "memories", "evidence_vectors")
DELTA_INTERVAL = 0.04  # seconds between answer_delta events while the answer streams


@dataclass(frozen=True)
class QueuedAsk:
    turn_id: str
    question: str
    conversation_id: uuid.UUID | None
    # When the question arrived on the socket: time_to_plan_ms / time_to_answer_ms start here.
    received_at: float = field(default_factory=turn_trace.now)


@dataclass(frozen=True)
class Followups:
    """Work for after the answer is sent: never part of the reply time."""

    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    # The instant citation check, and what the follow-up check needs when it is pending.
    check: AnswerCheck | None = None
    ranked: list[Evidence] = field(default_factory=list)
    memories: list[str] = field(default_factory=list)
    evidence_vectors: dict[str, list[float]] = field(default_factory=dict)


Background = Callable[[Coroutine[Any, Any, None]], None]


def _updates(chunk: Any) -> list[tuple[str, Any]]: 
    data = chunk["data"] if isinstance(chunk, dict) and chunk.get("type") == "updates" else chunk
    return list(data.items()) if isinstance(data, dict) else []


def _plan_event(turn_id: str, plan: RetrievalPlan) -> dict[str, Any]:
    return {
        "type": "plan",
        "turn_id": turn_id,
        "route": plan.route.value,
        "reasoning": plan.reasoning,
        "steps": [
            {
                "source": s.source.value,
                "keywords": s.keywords,
                "status": s.status,
                "person": s.person,
                "time_range": s.time_range.value,
            }
            for s in plan.steps
        ],
    }


async def run_graph(
    graph_input: dict[str, Any],
    on_plan: Callable[[RetrievalPlan, str], Awaitable[None]],
    on_delta: Callable[[str], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    """Run the agent within the turn time limit. on_plan is called as soon as the plan exists,
    with who made it: "planner", or the router's method ("rule", "semantic"); on_delta with
    each piece of the answer while the model writes it.
    Returns the final values of _KEEP. Shared by the WebSocket turn and the HTTP /chat route."""
    result: dict[str, Any] = {}
    try:
        async with asyncio.timeout(get_settings().turn_timeout_seconds):
            async for chunk in graph.astream(graph_input, stream_mode=["updates", "custom"]):
                mode, data = chunk if isinstance(chunk, tuple) else ("updates", chunk)
                if mode == "custom":
                    if on_delta is not None and isinstance(data, dict) and data.get("answer_delta"):
                        await on_delta(str(data["answer_delta"]))
                    continue
                for node, update in _updates(data):
                    if not isinstance(update, dict):
                        continue
                    for key in _KEEP:
                        if key in update:
                            result[key] = update[key]
                    if "plan" in update:
                        await on_plan(update["plan"], update.get("plan_source", "planner"))
    except TimeoutError:
        log.error("turn_timed_out")  # the caller handles it like any failed run
        raise
    return result


class DeltaSender:
    """Sends the answer text as answer_delta events while the model writes it.

    The first piece goes out at once (time to first token); later pieces are combined and sent
    at most every DELTA_INTERVAL seconds, so a long answer is not hundreds of tiny messages.
    flush() sends the rest; it is called before the answer event, which always follows.
    """

    def __init__(self, turn_id: str, emit: Emit, turn: turn_trace.ChatTurn) -> None:
        self._turn_id, self._emit, self._turn = turn_id, emit, turn
        self._pending: list[str] = []
        self._last_sent: float | None = None

    async def add(self, text: str) -> None:
        self._pending.append(text)
        now = time.perf_counter()
        if self._last_sent is None:
            self._turn.first_token_sent()
        if self._last_sent is None or now - self._last_sent >= DELTA_INTERVAL:
            await self.flush()

    async def flush(self) -> None:
        if not self._pending:
            return
        text, self._pending = "".join(self._pending), []
        self._last_sent = time.perf_counter()
        await self._emit({"type": "answer_delta", "turn_id": self._turn_id, "text": text})


def graph_input_for(
    user_id: uuid.UUID, question: str, start: conversations.TurnStart
) -> dict[str, Any]:
    """The agent's input, with the thread context already loaded by start_turn."""
    return {
        "question": question,
        "user_id": str(user_id),
        "conversation_id": str(start.conversation_id),
        "user_message_id": str(start.user_message_id),
        "connected": start.connected,
        "summary": start.summary,
        "recent_messages": start.recent_messages,
        "previous_route": start.previous_route,
    }


def evidence_counts(result: dict[str, Any]) -> dict[str, int]:
    """Evidence the answer was built from: ranked source items, plus recalled memories."""
    return {
        "evidence_count": len(result.get("ranked", [])),
        "memory_count": len(result.get("memories", [])),
    }


async def remove_failed_question(
    user_id: uuid.UUID, conversation_id: uuid.UUID, user_message_id: uuid.UUID
) -> None:
    """After a failed run, drop the unanswered question so a retry leaves no duplicate."""
    try:
        await conversations.remove_unanswered_question(user_id, conversation_id, user_message_id)
    except Exception:
        log.exception("unanswered_question_cleanup_failed")


async def run_turn(
    user_id: uuid.UUID, item: QueuedAsk, emit: Emit, background: Background | None = None
) -> None:
    """One question. The chat_turn span (a trace of its own) ends as soon as the answer is
    sent. The follow-up citation check, "done" and the background-job enqueue come after it,
    outside the reply time; with `background`, they run as a separate task, so the user's
    next question can start while they finish."""
    with turn_trace.chat_turn(item.turn_id, "websocket", item.received_at, new_trace=True) as turn:
        followups = await _run_turn(user_id, item, emit, turn)
        link = turn.span_context()
    if followups is None:
        return
    after = after_answer(user_id, item.turn_id, followups, emit, link)
    if background is None:
        await after
    else:
        background(after)


async def final_check_for(followups: Followups) -> AnswerCheck:
    """The follow-up citation check; on any failure, the instant marks, marked unchecked."""
    quick = followups.check
    assert quick is not None
    try:
        return await citations.final_check(quick, followups.ranked, followups.memories, followups.evidence_vectors)
    except Exception:
        log.exception("citation_followup_failed")
        return AnswerCheck(checked=False, sentences=quick.sentences, pending=False)


async def after_answer(
    user_id: uuid.UUID, turn_id: str, followups: Followups, emit: Emit, link: Any = None
) -> None:
    """After the answer was sent: the follow-up citation check (if pending), then "done",
    then the background jobs (summary, memory extraction)."""
    check = followups.check
    if check is not None and check.pending:
        with turn_trace.followup_span("citation_check_followup", link, turn_id=turn_id) as span:
            final = await final_check_for(followups)
            span.set_attributes(
                {"checked": final.checked, "sentences": len(final.sentences),
                 "sentences_flagged": sum(not s.verified for s in final.sentences)}
            )
            try:
                await conversations.update_message_check(
                    followups.conversation_id, followups.assistant_message_id, final.model_dump(mode="json")
                )
            except Exception:
                log.exception("citation_check_save_failed")  # history keeps the instant marks
            await emit(
                {
                    "type": "check_update",
                    "turn_id": turn_id,
                    "message_id": str(followups.assistant_message_id),
                    "check": final.model_dump(mode="json"),
                }
            )
    await emit({"type": "done", "turn_id": turn_id})
    await enqueue_turn_followups(
        user_id, followups.conversation_id, followups.user_message_id, followups.assistant_message_id
    )


async def _run_turn(
    user_id: uuid.UUID, item: QueuedAsk, emit: Emit, turn: turn_trace.ChatTurn
) -> Followups | None:
    """Returns what to do after the answer, or None when no answer was sent."""
    turn_id = item.turn_id
    conversation_id: uuid.UUID | None = None
    user_message_id: uuid.UUID | None = None
    answer_saved = False
    try:
        start = await conversations.start_turn(user_id, item.conversation_id, item.question)
        if start is None:
            turn.failed("failed", "conversation_not_found")
            await emit({"type": "error", "turn_id": turn_id, "code": "conversation_not_found"})
            return None
        conversation_id, user_message_id = start.conversation_id, start.user_message_id

        turn.conversation(str(conversation_id))
        await emit(
            {"type": "started", "turn_id": turn_id, "conversation_id": str(conversation_id)}
        )

        graph_input = graph_input_for(user_id, item.question, start)
        deltas = DeltaSender(turn_id, emit, turn)
        async def send_plan(plan: RetrievalPlan, decided_by: str) -> None:
            await emit(_plan_event(turn_id, plan))
            turn.plan_sent(plan.route.value, [s.source.value for s in plan.steps], decided_by)

        result = await run_graph(graph_input, send_plan, deltas.add)
        await deltas.flush()

        answer: str = result["answer"]
        meta = TurnMetadata.build(
            result["plan"], result.get("sources", []), result["citation_check"]
        ).to_json()
        assistant_message_id = await conversations.add_message(
            conversation_id, MessageRole.ASSISTANT, answer, meta
        )
        answer_saved = True

        await emit(
            {
                "type": "answer",
                "turn_id": turn_id,
                "conversation_id": str(conversation_id),
                "message_id": str(assistant_message_id),
                "answer": answer,
                "route": meta["route"],
                "sources": meta["sources"],
                "check": meta["check"],
            }
        )
        turn.answer_sent(**evidence_counts(result))
        return Followups(
            conversation_id,
            user_message_id,
            assistant_message_id,
            check=result["citation_check"],
            ranked=result.get("ranked", []),
            memories=result.get("memories", []),
            evidence_vectors=result.get("evidence_vectors", {}),
        )
    except Exception as exc:
        log.exception("turn_failed")
        turn.failed(turn_trace.outcome_for(exc), "run_failed")
        if conversation_id is not None and user_message_id is not None and not answer_saved:
            await remove_failed_question(user_id, conversation_id, user_message_id)
        await emit({"type": "error", "turn_id": turn_id, "code": "run_failed"})
        return None