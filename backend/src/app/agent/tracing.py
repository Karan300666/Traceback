"""A Logfire span per agent step, with safe summaries only (counts, route, error codes, no text)."""

import functools
from collections.abc import Awaitable, Callable
from typing import Any

import logfire

from app.agent.citations import AnswerCheck
from app.agent.plan import RetrievalPlan
from app.agent.router import RouteDecision

Node = Callable[[Any], Awaitable[dict[str, Any]]]


def summarize_update(update: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    decision = update.get("route_decision")
    if isinstance(decision, RouteDecision):
        out["router_label"] = decision.label.value
        out["router_method"] = decision.method
        if decision.score is not None:
            out["router_score"] = round(decision.score, 4)
        if decision.margin is not None:
            out["router_margin"] = round(decision.margin, 4)
        out["router_accepted"] = decision.accepted
    if "plan_source" in update:
        out["plan_source"] = update["plan_source"]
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
        out["citations_pending"] = check.pending
    return out


def source_of(payload: Any) -> dict[str, Any]:
    """fetch_source runs once per planned source: name the source on its span."""
    step = payload.get("step") if isinstance(payload, dict) else None
    source = getattr(getattr(step, "source", None), "value", None)
    return {"source": source} if source else {}


def traced(name: str, node: Node, attrs_from_input: Callable[[Any], dict[str, Any]] | None = None) -> Node:
    """Wrap a graph node in a span named after the node (load_context, planner, ...), a child
    of chat_turn. Keeps the signature, which LangGraph inspects."""

    @functools.wraps(node)
    async def wrapper(payload: Any) -> dict[str, Any]:
        attrs = {"node": name, **(attrs_from_input(payload) if attrs_from_input else {})}
        with logfire.span(name, _span_name=name, **attrs) as span:
            update = await node(payload)
            if isinstance(update, dict):
                summary = summarize_update(update)
                if name == "fetch_source":
                    summary["result_count"] = len(update.get("evidence", []))
                span.set_attributes(summary)
            return update

    return wrapper
