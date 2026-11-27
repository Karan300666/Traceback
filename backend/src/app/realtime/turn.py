import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import logfire
import structlog

from app.agent.graph import graph
from app.agent.plan import RetrievalPlan
from app.core.config import get_settings
from app.db.models import MessageRole
from app.jobs.enqueue import enqueue_turn_followups
from app.schemas.conversations import TurnMetadata
from app.services import connections, conversations

log = structlog.get_logger()

Emit = Callable[[dict[str, Any]], Awaitable[None]]
_KEEP = ("plan", "answer", "citation_check", "sources")


@dataclass(frozen=True)
class QueuedAsk:
    turn_id: str
    question: str
    conversation_id: uuid.UUID | None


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


async def remove_failed_question(
    user_id: uuid.UUID, conversation_id: uuid.UUID, user_message_id: uuid.UUID
) -> None:
    """After a failed run, drop the unanswered question so a retry leaves no duplicate."""
    try:
        await conversations.remove_unanswered_question(user_id, conversation_id, user_message_id)
    except Exception:
        log.exception("unanswered_question_cleanup_failed")


async def run_turn(user_id: uuid.UUID, item: QueuedAsk, emit: Emit) -> None:
    """One question, traced as a single "chat turn" span (ids and outcome only, no text)."""
    with logfire.span(
        "chat turn",
        turn_id=item.turn_id,
        user_id=str(user_id),
        new_conversation=item.conversation_id is None,
        question_chars=len(item.question),
    ) as span:

        async def traced_emit(event: dict[str, Any]) -> None:
            kind = event.get("type")
            if kind == "started":
                span.set_attribute("conversation_id", event["conversation_id"])
            elif kind == "plan":
                span.set_attributes({"route": event["route"], "steps": len(event["steps"])})
            elif kind == "answer":
                span.set_attributes({"outcome": "answered", "sources": len(event["sources"])})
            elif kind == "error":
                span.set_attributes({"outcome": "error", "error_code": event["code"]})
                span.set_level("error" if event["code"] == "run_failed" else "warning")
            await emit(event)

        await _run_turn(user_id, item, traced_emit)


async def _run_turn(user_id: uuid.UUID, item: QueuedAsk, emit: Emit) -> None:
    turn_id = item.turn_id
    conversation_id: uuid.UUID | None = None
    user_message_id: uuid.UUID | None = None
    answer_saved = False
    try:
        if item.conversation_id is None:
            conversation_id = await conversations.create_conversation(
                user_id, conversations.make_title(item.question)
            )
        elif await conversations.conversation_exists(user_id, item.conversation_id):
            conversation_id = item.conversation_id
        else:
            await emit({"type": "error", "turn_id": turn_id, "code": "conversation_not_found"})
            return

        user_message_id = await conversations.add_message(
            conversation_id, MessageRole.USER, item.question
        )
        await emit(
            {"type": "started", "turn_id": turn_id, "conversation_id": str(conversation_id)}
        )

        graph_input = {
            "question": item.question,
            "user_id": str(user_id),
            "conversation_id": str(conversation_id),
            "user_message_id": str(user_message_id),
            "connected": await connections.connected_sources(user_id),
        }
        result: dict[str, Any] = {}
        try:
            async with asyncio.timeout(get_settings().turn_timeout_seconds):
                async for chunk in graph.astream(graph_input, stream_mode="updates"):
                    for node, update in _updates(chunk):
                        if not isinstance(update, dict):
                            continue
                        for key in _KEEP:
                            if key in update:
                                result[key] = update[key]
                        if node == "planner" and "plan" in update:
                            await emit(_plan_event(turn_id, update["plan"]))
        except TimeoutError:
            log.error("turn_timed_out")  # handled below like any failed run
            raise

        answer: str = result["answer"]
        meta = TurnMetadata.build(
            result["plan"], result.get("sources", []), result["citation_check"]
        ).to_json()
        assistant_message_id = await conversations.add_message(
            conversation_id, MessageRole.ASSISTANT, answer, meta
        )
        answer_saved = True
        await enqueue_turn_followups(user_id, conversation_id, user_message_id, assistant_message_id)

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
        await emit({"type": "done", "turn_id": turn_id})
    except Exception:
        log.exception("turn_failed")
        if conversation_id is not None and user_message_id is not None and not answer_saved:
            await remove_failed_question(user_id, conversation_id, user_message_id)
        await emit({"type": "error", "turn_id": turn_id, "code": "run_failed"})