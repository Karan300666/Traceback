import asyncio
from typing import Any

import logfire
import structlog

from app.agent.nodes.planner import planner_node
from app.agent.nodes.retrieval import recall_texts
from app.agent.plan import RetrievalPlan, Route
from app.agent.router import (
    RouteDecision,
    example_index,
    plan_for,
    rule_route,
    semantic_route,
    skips_planner,
)
from app.agent.state import AgentState
from app.agent.tracing import summarize_update
from app.services.embeddings import embed_query

log = structlog.get_logger()


async def _planner(state: AgentState) -> dict[str, Any] | None:
    """The planner, run alongside the router. None when cancelled because the router decided.

    The cancellation is absorbed here (the task is never awaited after cancel()), so the span
    is not marked as an error: a cancelled planner is the expected outcome on that path.
    """
    with logfire.span("planner", _span_name="planner", node="planner") as span:
        try:
            update = await planner_node(state)
        except asyncio.CancelledError:
            span.set_attribute("cancelled", True)
            return None
        span.set_attributes(summarize_update(update))
        return update


async def _prefetch_memories(user_id: str, question: str, vector: list[float]) -> list[str] | None:
    """Memories for the question, recalled while the planner runs. None on error or when
    cancelled (the plan did not need memory); memory_search then works as before."""
    with logfire.span("memory_search", _span_name="memory_search", node="memory_search", prefetched=True) as span:
        try:
            memories = await recall_texts(user_id, question, vector)
        except asyncio.CancelledError:
            span.set_attribute("cancelled", True)
            return None
        except Exception:
            log.exception("memory_prefetch_failed")
            return None
        span.set_attribute("memories_count", len(memories))
        return memories


async def _semantic(question: str) -> tuple[RouteDecision, list[float]] | None:
    try:
        question_vector, index = await asyncio.gather(embed_query(question), example_index())
    except Exception:
        log.exception("router_embedding_failed")  # the planner still answers the question
        return None
    return semantic_route(question_vector, index), question_vector


async def _use_prefetched(
    plan: RetrievalPlan, question: str, recall: "asyncio.Task[list[str] | None] | None"
) -> dict[str, Any]:
    """{"memories": [...]} when the plan needs memory and the prefetch can stand in for
    memory_search; otherwise {} (memory_search then recalls with the planner's query).

    A search-only plan also gets the prefetched memories when some were relevant enough to be
    recalled: the planner cannot see them, and a question like "which day is my one-to-one with
    Priya?" is often answered by one. They are already being fetched, so this costs no request."""
    if recall is None or plan.route == Route.NO_RETRIEVAL:
        return {}
    memories = await recall
    if memories is None:
        return {}
    if plan.route == Route.EXTERNAL:
        return {"memories": memories} if memories else {}
    if not memories and plan.memory_query not in (None, question):
        return {}  # nothing for the question itself: let the planner's own query try
    return {"memories": memories}


async def route_question(state: AgentState) -> dict[str, Any]:
    """Make the plan: by rule (small talk), by the semantic router, or by the planner.

    The planner starts at once, alongside the router's embedding call, so a question the
    router cannot decide waits only for the planner; when the router decides, the planner is
    cancelled. As soon as the question's vector exists, the user's memories are recalled with
    it, also while the planner runs. The vector is kept in the state for later steps.
    """
    question = state["question"]
    decision = rule_route(question)
    if decision is not None:
        return {"route_decision": decision, "plan": plan_for(decision, question), "plan_source": "rule"}

    planner_task = asyncio.create_task(_planner(state))
    recall: asyncio.Task[list[str] | None] | None = None
    try:
        semantic = await _semantic(question)
        update: dict[str, Any] = {}
        if semantic is not None:
            decision, question_vector = semantic
            update = {"route_decision": decision, "question_vector": question_vector}
            if state.get("user_id"):
                recall = asyncio.create_task(_prefetch_memories(state["user_id"], question, question_vector))
            if skips_planner(decision, state.get("previous_route")):
                planner_task.cancel()
                plan = plan_for(decision, question)
                memories = await _use_prefetched(plan, question, recall)
                return {**update, **memories, "plan": plan, "plan_source": "semantic"}
        planned = await planner_task
        if planned is None:  # only if something else cancelled it
            raise asyncio.CancelledError
        memories = await _use_prefetched(planned["plan"], question, recall)
        return {**update, **planned, **memories, "plan_source": "planner"}
    finally:
        # No-ops once finished; otherwise the plan did not need them, or the turn was cancelled.
        planner_task.cancel()
        if recall is not None:
            recall.cancel()
