"""Plan validation: a step is kept when its source's search tool can run it."""

import pytest

from app.agent.nodes.planner import (
    PlanError,
    cover_sources,
    fallback_keywords,
    fallback_plan,
    usable,
    validate_plan,
)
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


def test_small_mistakes_are_repaired_not_rejected() -> None:
    no_query = RetrievalPlan(reasoning="x", route=Route.BOTH, memory_query=None, steps=[step(Source.GMAIL, ["okta"])])
    repaired = validate_plan(no_query, ALL, "Did Brightline send the Okta metadata?")
    assert repaired.route == Route.BOTH and repaired.memory_query == "Did Brightline send the Okta metadata?"
    both_without_steps = RetrievalPlan(reasoning="x", route=Route.BOTH, memory_query="role", steps=[step(Source.GMAIL, [])])
    assert validate_plan(both_without_steps, ALL).route == Route.MEMORY
    with pytest.raises(PlanError):  # without the question there is nothing to recall with
        validate_plan(no_query, ALL)


def test_fallback_keywords_are_the_distinctive_words() -> None:
    assert fallback_keywords("Did Brightline send their Okta metadata, and where is the SSO setup now?") == [
        "Brightline", "Okta", "SSO"]
    assert fallback_keywords("What is it?") == ["What is it?"]  # nothing distinctive: the question
    plan = fallback_plan("When is KST-124 due?", {Source.JIRA})
    assert plan.steps[0].keywords == ["KST-124", "due"]


def test_every_connected_source_is_searched() -> None:
    plan = RetrievalPlan(reasoning="x", route=Route.EXTERNAL, memory_query=None,
                         steps=[step(Source.JIRA, ["load testing"], status="done", time_range=TimeRange.LAST_7_DAYS)])
    covered = cover_sources(plan, ALL)
    assert [s.source for s in covered.steps] == [Source.JIRA, Source.GMAIL, Source.NOTION]
    gmail = covered.steps[1]
    assert gmail.keywords == ["load testing"] and gmail.status is None and gmail.time_range == TimeRange.ANY
    # Nothing to add: all sources planned, a memory plan, or a step the source cannot run.
    assert cover_sources(covered, ALL) == covered
    memory = RetrievalPlan(reasoning="x", route=Route.MEMORY, memory_query="role", steps=[])
    assert cover_sources(memory, ALL) == memory
    status_only = RetrievalPlan(reasoning="x", route=Route.EXTERNAL, memory_query=None,
                                steps=[step(Source.JIRA, [], status="in progress")])
    assert [s.source for s in cover_sources(status_only, ALL).steps] == [Source.JIRA]  # gmail, notion need words
