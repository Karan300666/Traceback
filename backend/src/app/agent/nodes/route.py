import asyncio
from typing import Any

import logfire
import structlog

from app.agent.nodes.planner import planner_node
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


async def _semantic(question: str) -> tuple[RouteDecision, list[float]] | None:
    try:
        question_vector, index = await asyncio.gather(embed_query(question), example_index())
    except Exception:
        log.exception("router_embedding_failed")  # the planner still answers the question
        return None
    return semantic_route(question_vector, index), question_vector


async def route_question(state: AgentState) -> dict[str, Any]:
    """Make the plan: by rule (small talk), by the semantic router, or by the planner.

    The planner starts at once, alongside the router's embedding call, so a question the
    router cannot decide waits only for the planner. When the router decides, the planner is
    cancelled. The question's vector is kept in the state for later steps.
    """
    question = state["question"]
    decision = rule_route(question)
    if decision is not None:
        return {"route_decision": decision, "plan": plan_for(decision, question), "plan_source": "rule"}

    planner_task = asyncio.create_task(_planner(state))
    try:
        semantic = await _semantic(question)
        update: dict[str, Any] = {}
        if semantic is not None:
            decision, question_vector = semantic
            update = {"route_decision": decision, "question_vector": question_vector}
            if skips_planner(decision, state.get("previous_route")):
                planner_task.cancel()
                return {**update, "plan": plan_for(decision, question), "plan_source": "semantic"}
        planned = await planner_task
        if planned is None:  # only if something else cancelled it
            raise asyncio.CancelledError
        return {**update, **planned, "plan_source": "planner"}
    finally:
        planner_task.cancel()  # no-op once finished; stops it if this turn is cancelled
