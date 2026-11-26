import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import structlog

from app.agent.graph import graph
from app.agent.plan import RetrievalPlan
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


async def run_turn(user_id: uuid.UUID, item: QueuedAsk, emit: Emit) -> None:
    turn_id = item.turn_id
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
        async for chunk in graph.astream(graph_input, stream_mode="updates"):
            for node, update in _updates(chunk):
                if not isinstance(update, dict):
                    continue
                for key in _KEEP:
                    if key in update:
                        result[key] = update[key]
                if node == "planner" and "plan" in update:
                    await emit(_plan_event(turn_id, update["plan"]))

        answer: str = result["answer"]
        meta = TurnMetadata.build(
            result["plan"], result.get("sources", []), result["citation_check"]
        ).to_json()
        assistant_message_id = await conversations.add_message(
            conversation_id, MessageRole.ASSISTANT, answer, meta
        )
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
        await emit({"type": "error", "turn_id": turn_id, "code": "run_failed"})