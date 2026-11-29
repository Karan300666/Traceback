"""The fast router: rules for small talk (no model call) and the graph paths it opens."""

from typing import Any

import pytest

from app.agent.graph import graph
from app.agent.plan import RetrievalPlan, Route
from app.agent.router import RouteLabel, is_small_talk, rule_route
from app.services import llm


@pytest.mark.parametrize(
    "question",
    [
        "hi", "Hello!", "hey there", "Good morning :)", "thanks", "Thanks!!", "thank you, that helps",
        "ok great", "OK", "got it, thanks", "bye", "see you later", "how are you?", "cheers",
        "Thank you so much, have a great day!", "perfect thanks",
    ],
)
def test_small_talk_is_recognised(question: str) -> None:
    assert is_small_talk(question)
    decision = rule_route(question)
    assert decision is not None and decision.label == RouteLabel.SMALL_TALK and decision.method == "rule"


@pytest.mark.parametrize(
    "question",
    [
        "hi, what's on my calendar today?",
        "thanks, and what about the invoice?",
        "What is an API?",
        "hello world program in python",
        "ok so what did Sam say about the launch",
        "great, which Jira issues are blocked?",
        "bye bye bye bye bye bye bye bye bye",  # more than MAX_SMALL_TALK_WORDS
        "",
        "???",
    ],
)
def test_anything_else_goes_on_to_the_planner(question: str) -> None:
    assert not is_small_talk(question)
    assert rule_route(question) is None


class FakeLLM:
    def __init__(self) -> None:
        self.tiers: list[str] = []
        self.structured: list[str] = []

    async def generate(self, prompt: str, system: str | None = None, *, tier: str = "fast") -> str:
        self.tiers.append(tier)
        return "Hello! How can I help?"

    async def generate_structured(self, prompt: str, schema: type[Any], system: str | None = None) -> Any:
        self.structured.append(schema.__name__)
        return RetrievalPlan(reasoning="General.", route=Route.NO_RETRIEVAL, memory_query=None, steps=[])


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    fake = FakeLLM()
    monkeypatch.setattr(llm, "generate", fake.generate)
    monkeypatch.setattr(llm, "generate_structured", fake.generate_structured)
    return fake


async def test_small_talk_skips_the_planner_and_uses_the_small_talk_tier(fake_llm: FakeLLM) -> None:
    result = await graph.ainvoke({"question": "thanks!", "user_id": "u", "connected": ["gmail"]})

    assert fake_llm.structured == []  # no planner call
    assert fake_llm.tiers == ["small_talk"]  # one answer call, fast model without reasoning
    assert result["plan"].route == Route.NO_RETRIEVAL
    assert result["route_decision"].label == RouteLabel.SMALL_TALK
    assert result["citation_check"].checked is False  # nothing to check without retrieval


async def test_other_questions_still_go_through_the_planner(fake_llm: FakeLLM) -> None:
    result = await graph.ainvoke({"question": "What is an API?", "user_id": "u", "connected": []})

    assert fake_llm.structured == ["RetrievalPlan"]
    assert fake_llm.tiers == ["answer"]
    assert "route_decision" not in result


async def test_small_talk_tier_runs_the_fast_model_without_reasoning(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[dict[str, Any]] = []

    class Responses:
        async def create(self, **request: Any) -> Any:
            requests.append(request)
            raise RuntimeError("stop here")

    class Client:
        responses = Responses()

    monkeypatch.setattr(llm, "_client", lambda: Client())
    with pytest.raises(RuntimeError):
        await llm.generate("hi", tier="small_talk")

    settings = llm.get_settings()
    assert requests[0]["model"] == settings.openai_model_fast
    assert requests[0]["reasoning"] == {"effort": "none"}
