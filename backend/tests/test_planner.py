"""Plan validation: a step is kept when its source's search tool can run it."""

import pytest

from app.agent.nodes.planner import PlanError, usable, validate_plan
from app.agent.plan import RetrievalPlan, Route, SearchStep, Source, TimeRange

ALL = {Source.GMAIL, Source.NOTION, Source.JIRA}


def step(source: Source, keywords: list[str], status: str | None = None, person: str | None = None,
         time_range: TimeRange = TimeRange.ANY) -> SearchStep:
    return SearchStep(source=source, keywords=keywords, status=status, person=person, time_range=time_range)


@pytest.mark.parametrize(
    ("search_step", "ok"),
    [
        (step(Source.JIRA, [], status="in progress"), True),  # "Which issues are in progress?"
        (step(Source.JIRA, [], time_range=TimeRange.LAST_7_DAYS), True),
        (step(Source.JIRA, []), True),  # the tool bounds it to recent issues
        (step(Source.GMAIL, [], person="Priya"), True),
        (step(Source.GMAIL, []), False),
        (step(Source.GMAIL, ["  "]), False),
        (step(Source.GMAIL, ["invoice"]), True),
        (step(Source.NOTION, [], person="Priya"), False),  # title search needs words
        (step(Source.NOTION, ["roadmap"]), True),
    ],
)
def test_usable_matches_what_each_tool_can_search(search_step: SearchStep, ok: bool) -> None:
    assert usable(search_step) is ok


def test_status_only_jira_plan_is_valid() -> None:
    plan = RetrievalPlan(reasoning="Jira status filter.", route=Route.EXTERNAL, memory_query=None,
                         steps=[step(Source.JIRA, [], status="in progress")])
    assert validate_plan(plan, ALL).steps == plan.steps


def test_plan_with_no_runnable_step_is_still_rejected() -> None:
    plan = RetrievalPlan(reasoning="x", route=Route.EXTERNAL, memory_query=None,
                         steps=[step(Source.GMAIL, []), step(Source.JIRA, ["x"])])
    with pytest.raises(PlanError):
        validate_plan(plan, {Source.GMAIL})  # jira is not connected; gmail step has nothing to search
