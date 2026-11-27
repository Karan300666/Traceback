"""A Logfire span per agent step, with safe summaries only (counts, route, error codes, no text)."""

import functools
from collections.abc import Awaitable, Callable
from typing import Any

import logfire

from app.agent.citations import AnswerCheck
from app.agent.plan import RetrievalPlan

Node = Callable[[Any], Awaitable[dict[str, Any]]]


def _summary(update: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    plan = update.get("plan")
    if isinstance(plan, RetrievalPlan):
        out["route"] = plan.route.value
        out["steps"] = len(plan.steps)
        out["sources"] = sorted({s.source.value for s in plan.steps})
        out["uses_memory"] = plan.memory_query is not None
    if "evidence" in update:
        out["evidence_count"] = len(update["evidence"])
        out["evidence_sources"] = sorted({e.source.value for e in update["evidence"]})
    if update.get("errors"):
        out["source_errors"] = list(update["errors"])  # e.g. "gmail is not connected"; no user text
    for key in ("merged", "ranked", "memories", "sources"):
        if key in update:
            out[f"{key}_count"] = len(update[key])
    if "answer" in update:
        out["answer_chars"] = len(update["answer"])
    check = update.get("citation_check")
    if isinstance(check, AnswerCheck):
        out["citations_checked"] = check.checked
        out["sentences"] = len(check.sentences)
        out["sentences_flagged"] = sum(not s.verified for s in check.sentences)
    return out


def traced(name: str, node: Node) -> Node:
    """Wrap a graph node in a span. Keeps the signature, which LangGraph inspects."""

    @functools.wraps(node)
    async def wrapper(payload: Any) -> dict[str, Any]:
        with logfire.span("agent {node}", node=name) as span:
            update = await node(payload)
            if isinstance(update, dict):
                span.set_attributes(_summary(update))
            return update

    return wrapper
