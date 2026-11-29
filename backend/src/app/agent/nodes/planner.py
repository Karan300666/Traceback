from datetime import date
from pathlib import Path
from typing import Any

import structlog

from app.agent.plan import RetrievalPlan, Route, SearchStep, Source, TimeRange
from app.agent.state import AgentState
from app.services import llm

log = structlog.get_logger()

SYSTEM_PROMPT = (
    Path(__file__).resolve().parents[1] / "prompts" / "planner.md"
).read_text(encoding="utf-8")

MAX_STEPS = 6


class PlanError(ValueError):
    pass


def usable(step: SearchStep) -> bool:
    """Whether the source's search tool can run this step.

    Jira always can: status, person and time range are filters, and with nothing else it
    searches recently updated issues ("Which issues are in progress?" has no keywords).
    Gmail needs keywords or a person; Notion searches titles, so it needs keywords.
    """
    has_keywords = any(k.strip() for k in step.keywords)
    if step.source == Source.JIRA:
        return True
    if step.source == Source.GMAIL:
        return has_keywords or bool(step.person and step.person.strip())
    return has_keywords


def validate_plan(plan: RetrievalPlan, connected: set[Source]) -> RetrievalPlan:
    steps = [s for s in plan.steps if s.source in connected and usable(s)][:MAX_STEPS]
    memory_query = plan.memory_query.strip() if plan.memory_query else None
    wants_memory = plan.route in (Route.MEMORY, Route.BOTH)
    wants_external = plan.route in (Route.EXTERNAL, Route.BOTH)

    if wants_memory and not memory_query:
        raise PlanError("memory route without a memory_query")
    if wants_external and not steps:
        raise PlanError("external route without usable steps")

    return RetrievalPlan(
        reasoning=plan.reasoning,
        route=plan.route,
        memory_query=memory_query if wants_memory else None,
        steps=steps if wants_external else [],
    )


def fallback_plan(question: str, connected: set[Source]) -> RetrievalPlan:
    steps = [
        SearchStep(
            source=source,
            keywords=[question],
            status=None,
            person=None,
            time_range=TimeRange.ANY,
        )
        for source in sorted(connected)
    ]
    return RetrievalPlan(
        reasoning="Fallback plan: the planner output was invalid.",
        route=Route.BOTH if connected else Route.MEMORY,
        memory_query=question,
        steps=steps,
    )


def _build_prompt(
    question: str,
    summary: str | None,
    recent_messages: list[dict[str, str]],
    connected: set[Source],
    today: date,
) -> str:
    recent = "\n".join(f"{m['role']}: {m['content']}" for m in recent_messages) or "(none)"
    sources = ", ".join(sorted(connected)) or "(none)"
    return (
        f"Today's date: {today.isoformat()}\n"
        f"Connected sources: {sources}\n\n"
        f"<conversation_summary>\n{summary or '(none)'}\n</conversation_summary>\n\n"
        f"<recent_messages>\n{recent}\n</recent_messages>\n\n"
        f"<question>\n{question}\n</question>"
    )


async def plan_question(
    *,
    question: str,
    summary: str | None,
    recent_messages: list[dict[str, str]],
    connected: set[Source],
    today: date | None = None,
) -> RetrievalPlan:
    prompt = _build_prompt(
        question, summary, recent_messages, connected, today or date.today()
    )
    for attempt in (1, 2):
        try:
            raw = await llm.generate_structured(prompt, RetrievalPlan, system=SYSTEM_PROMPT)
            plan = validate_plan(raw, connected)
        except ValueError as exc:
            log.warning("plan_invalid", attempt=attempt, error=str(exc))
            continue
        log.info("plan_created", route=plan.route, steps=len(plan.steps))
        return plan

    log.error("plan_fallback_used")
    return fallback_plan(question, connected)


async def planner_node(state: AgentState) -> dict[str, Any]:
    plan = await plan_question(
        question=state["question"],
        summary=state.get("summary"),
        recent_messages=state.get("recent_messages", []),
        connected={Source(s) for s in state["connected"]},
    )
    return {"plan": plan}