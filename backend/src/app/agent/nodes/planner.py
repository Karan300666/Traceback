from datetime import date
from pathlib import Path
from typing import Any

import structlog

from app.agent.plan import RetrievalPlan, Route, SearchStep, Source, TimeRange
from app.agent.state import AgentState
from app.core.config import get_settings
from app.services import llm
from app.tools import fixtures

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


def validate_plan(plan: RetrievalPlan, connected: set[Source], question: str | None = None) -> RetrievalPlan:
    """The plan, with small mistakes repaired rather than rejected (a rejected plan costs another
    planner call, then the fallback): a memory route without a memory_query recalls with the
    question; "both" without a usable step needs memory only. Only a search plan with nothing
    to search is rejected."""
    steps = [s for s in plan.steps if s.source in connected and usable(s)][:MAX_STEPS]
    memory_query = plan.memory_query.strip() if plan.memory_query else None
    route = plan.route
    if route == Route.BOTH and not steps:
        route = Route.MEMORY
    wants_memory = route in (Route.MEMORY, Route.BOTH)
    wants_external = route in (Route.EXTERNAL, Route.BOTH)

    if wants_memory and not memory_query:
        if not question:
            raise PlanError("memory route without a memory_query")
        memory_query = question
    if wants_external and not steps:
        raise PlanError("external route without usable steps")

    return RetrievalPlan(
        reasoning=plan.reasoning,
        route=route,
        memory_query=memory_query if wants_memory else None,
        steps=steps if wants_external else [],
    )


_QUESTION_WORDS = {
    "a", "about", "after", "all", "am", "an", "and", "any", "are", "at", "be", "been", "before", "by",
    "can", "could", "did", "do", "does", "for", "from", "get", "got", "had", "has", "have", "how",
    "i", "in", "into", "is", "it", "its", "me", "my", "now", "of", "on", "or", "our", "should",
    "so", "still", "that", "the", "their", "them", "there", "these", "they", "this", "to", "us",
    "was", "we", "were", "what", "when", "where", "which", "who", "whom", "why", "will", "with",
    "would", "you", "your", "send", "sent", "tell", "show", "find", "give", "know", "set", "up",
}
MAX_FALLBACK_KEYWORDS = 3


def fallback_keywords(question: str) -> list[str]:
    """Distinctive words of the question for the fallback plan, names first ("Did Brightline
    send their Okta metadata?" -> Brightline, Okta, metadata). The whole question as one
    keyword finds nothing in title and phrase searches."""
    words = [w.strip(".,;:!?\"'()") for w in question.split()]
    words = [w for w in words if len(w) > 2 and w.lower() not in _QUESTION_WORDS]
    unique = list(dict.fromkeys(words))
    names = [w for w in unique if w[0].isupper() or any(c.isdigit() for c in w)]
    rest = [w for w in unique if w not in names]
    return (names + rest)[:MAX_FALLBACK_KEYWORDS] or [question]


def fallback_plan(question: str, connected: set[Source]) -> RetrievalPlan:
    keywords = fallback_keywords(question)
    steps = [
        SearchStep(
            source=source,
            keywords=keywords,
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
            plan = validate_plan(raw, connected, question)
        except ValueError as exc:
            log.warning("plan_invalid", attempt=attempt, error=str(exc))
            continue
        log.info("plan_created", route=plan.route, steps=len(plan.steps))
        return plan

    log.error("plan_fallback_used")
    return fallback_plan(question, connected)


def cover_sources(plan: RetrievalPlan, connected: set[Source]) -> RetrievalPlan:
    """A search plan that also searches every connected source the planner left out, with the
    plan's keywords (and person). Status filters are Jira's and time ranges are left out, so
    the extra searches stay broad. Sources a step could not run in are skipped."""
    if plan.route not in (Route.EXTERNAL, Route.BOTH) or not plan.steps:
        return plan
    keywords = list(dict.fromkeys(k for s in plan.steps for k in s.keywords if k.strip()))[:MAX_FALLBACK_KEYWORDS]
    person = next((s.person for s in plan.steps if s.person), None)
    planned = {s.source for s in plan.steps}
    extra = [
        step
        for source in sorted(connected - planned)
        if usable(step := SearchStep(source=source, keywords=keywords, status=None, person=person,
                                     time_range=TimeRange.ANY))
    ]
    if not extra:
        return plan
    return plan.model_copy(update={"steps": [*plan.steps, *extra]})


async def planner_node(state: AgentState) -> dict[str, Any]:
    connected = {Source(s) for s in state["connected"]}
    plan = await plan_question(
        question=state["question"],
        summary=state.get("summary"),
        recent_messages=state.get("recent_messages", []),
        connected=connected,
        today=fixtures.today(),  # None (the real date) unless in fixtures mode
    )
    if get_settings().planner_search_all_sources:
        plan = cover_sources(plan, connected)
    return {"plan": plan}