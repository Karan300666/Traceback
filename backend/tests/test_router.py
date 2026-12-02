"""The fast router: rules for small talk (no model call), the semantic router with its
threshold fallback, and the graph paths they open."""

import asyncio
import os
import time
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.agent import router
from app.agent.citations import JudgeResult
from app.agent.graph import graph
from app.agent.nodes import retrieval, route
from app.agent.plan import RetrievalPlan, Route, SearchStep, Source, TimeRange
from app.agent.router import (
    ExampleIndex,
    RouteDecision,
    RouteLabel,
    decide,
    is_small_talk,
    route_scores,
    rule_route,
    skips_planner,
)
from app.db.models import MemoryType
from app.memory.recall import RecalledMemory
from app.services import llm

S, G, SEARCH, MEM = RouteLabel.SMALL_TALK, RouteLabel.GENERAL, RouteLabel.NEEDS_SEARCH, RouteLabel.NEEDS_MEMORY


# ---------- rules ----------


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
    assert decision is not None and decision.label == S and decision.method == "rule"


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
def test_anything_else_is_not_small_talk_by_rule(question: str) -> None:
    assert not is_small_talk(question)
    assert rule_route(question) is None


# ---------- semantic decision ----------


def test_decide_accepts_only_a_close_and_clear_match() -> None:
    scores = {S: 0.10, G: 0.40, SEARCH: 0.30, MEM: 0.05}
    d = decide(scores, min_similarity=0.25, min_margin=0.08)
    assert (d.label, d.accepted, d.method) == (G, True, "semantic")
    assert d.score == pytest.approx(0.40) and d.margin == pytest.approx(0.10)

    assert decide(scores, min_similarity=0.45, min_margin=0.08).accepted is False  # too far
    assert decide(scores, min_similarity=0.25, min_margin=0.12).accepted is False  # too close to call
    assert decide({G: 0.5, SEARCH: 0.5}, min_similarity=0.25, min_margin=0.01).accepted is False


def test_route_score_is_the_mean_of_the_two_closest_examples() -> None:
    index = ExampleIndex(key="k", version=1, labels=[G, G, G, SEARCH],
                         vectors=[[1.0, 0.0], [0.6, 0.8], [0.0, 1.0], [0.0, 1.0]])
    scores = route_scores([2.0, 0.0], index)  # not unit length: normalised first
    assert scores[G] == pytest.approx((1.0 + 0.6) / 2)
    assert scores[SEARCH] == pytest.approx(0.0)


# ---------- example vectors: computed once per process ----------


class FakeExampleEmbeddings:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self.batches: list[int] = []  # number of texts per embedding call
        self.fail = False
        self.path = tmp_path / "router_examples.toml"
        self.write('general = ["what is a mutex?"]\nneeds_search = ["emails from Dana"]\n')
        monkeypatch.setattr(router, "EXAMPLES_PATH", self.path)
        monkeypatch.setattr(router, "embed_many", self.embed_many)
        monkeypatch.setattr(router, "_index", None)
        monkeypatch.setattr(router, "_parsed", None)

    def write(self, body: str) -> None:
        self.path.write_text(f"version = {len(self.batches) + 1}\n{body}", encoding="utf-8")

    async def embed_many(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        await asyncio.sleep(0.01)  # let concurrent callers pile up behind the first
        if self.fail:
            raise RuntimeError("embeddings down")
        self.batches.append(len(texts))
        return [[1.0, float(i)] for i in range(len(texts))]


@pytest.fixture
def example_embeddings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeExampleEmbeddings:
    return FakeExampleEmbeddings(monkeypatch, tmp_path)


async def test_router_examples_are_embedded_once_for_concurrent_and_later_questions(
    example_embeddings: FakeExampleEmbeddings,
) -> None:
    indexes = await asyncio.gather(*(router.example_index() for _ in range(5)))
    again = await router.example_index()

    assert example_embeddings.batches == [2]  # one batched call for both examples
    assert all(index is again for index in indexes)
    assert again.labels == [G, SEARCH]


async def test_router_examples_are_embedded_again_when_the_file_changes(
    example_embeddings: FakeExampleEmbeddings,
) -> None:
    first = await router.example_index()
    example_embeddings.write('general = ["what is a mutex?", "explain DNS"]\n')
    os.utime(example_embeddings.path, ns=(time.time_ns(), time.time_ns() + 10**9))  # coarse clocks
    second = await router.example_index()

    assert example_embeddings.batches == [2, 2]
    assert second.key != first.key and second.version == 2
    assert await router.example_index() is second


async def test_router_examples_are_keyed_by_the_embedding_model(
    example_embeddings: FakeExampleEmbeddings, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = await router.example_index()
    monkeypatch.setattr(router, "EMBEDDING_MODEL", "another-embedding-model")
    monkeypatch.setattr(router, "_parsed", None)

    assert (await router.example_index()).key != first.key
    assert len(example_embeddings.batches) == 2


async def test_a_failed_example_embedding_is_retried_on_the_next_question(
    example_embeddings: FakeExampleEmbeddings,
) -> None:
    example_embeddings.fail = True
    with pytest.raises(RuntimeError):
        await router.example_index()

    example_embeddings.fail = False
    index = await router.example_index()
    assert example_embeddings.batches == [2] and index.labels == [G, SEARCH]


def _decision(label: RouteLabel, accepted: bool = True) -> RouteDecision:
    return RouteDecision(label=label, method="semantic", score=0.5, margin=0.2, accepted=accepted)


@pytest.mark.parametrize(
    ("decision", "previous_route", "skips"),
    [
        (_decision(G), None, True),
        (_decision(G), "no_retrieval", True),
        (_decision(G), "external", False),  # a follow-up to a search: let the planner see it
        (_decision(G), "memory", False),
        (_decision(MEM), "external", True),
        (_decision(S), "both", True),
        (_decision(SEARCH), None, False),  # the planner writes the search keywords
        (_decision(G, accepted=False), None, False),
        (_decision(MEM, accepted=False), None, False),
    ],
)
def test_when_the_router_replaces_the_planner(
    decision: RouteDecision, previous_route: str | None, skips: bool
) -> None:
    assert skips_planner(decision, previous_route) is skips


# ---------- graph paths ----------


class FakeLLM:
    """Structured calls take a moment, like a real request, so a cancelled planner can be seen:
    `started` lists every call made, `structured` only those that finished."""

    def __init__(self) -> None:
        self.tiers: list[str] = []
        self.started: list[str] = []
        self.structured: list[str] = []
        self.plan = RetrievalPlan(reasoning="General.", route=Route.NO_RETRIEVAL, memory_query=None, steps=[])

    async def generate(self, prompt: str, system: str | None = None, *, tier: str = "fast",
                       on_delta: Any = None) -> str:
        self.tiers.append(tier)
        if on_delta is not None:
            await on_delta("Hello! ")
            await on_delta("How can I help?")
        return "Hello! How can I help?"

    async def generate_structured(self, prompt: str, schema: type[Any], system: str | None = None) -> Any:
        self.started.append(schema.__name__)
        await asyncio.sleep(0.05)
        self.structured.append(schema.__name__)
        if schema is JudgeResult:
            return JudgeResult(verdicts=[])
        return self.plan


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    fake = FakeLLM()
    monkeypatch.setattr(llm, "generate", fake.generate)
    monkeypatch.setattr(llm, "generate_structured", fake.generate_structured)
    return fake


# Four-dimensional "embeddings", one axis per route: a question vector says how close the
# question is to each route's examples.
INDEX = ExampleIndex(
    key="test",
    version=1,
    labels=[S, G, SEARCH, MEM],
    vectors=[[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
)


class FakeRouterEmbeddings:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.vector: list[float] = [0.0, 0.0, 0.0, 0.0]
        self.fail = False
        self.calls = 0
        monkeypatch.setattr(route, "embed_query", self.embed_query)
        monkeypatch.setattr(route, "example_index", self.example_index)

    async def embed_query(self, text: str) -> list[float]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("embeddings down")
        return self.vector

    async def example_index(self) -> ExampleIndex:
        return INDEX


@pytest.fixture
def router_vectors(monkeypatch: pytest.MonkeyPatch) -> FakeRouterEmbeddings:
    return FakeRouterEmbeddings(monkeypatch)


async def test_small_talk_skips_the_planner_and_uses_the_small_talk_tier(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings
) -> None:
    result = await graph.ainvoke({"question": "thanks!", "user_id": "u", "connected": ["gmail"]})

    assert fake_llm.started == []  # no planner call, not even a cancelled one
    assert fake_llm.tiers == ["small_talk"]  # one answer call, fast model without reasoning
    assert result["plan_source"] == "rule"
    assert result["plan"].route == Route.NO_RETRIEVAL
    assert result["route_decision"].label == S
    assert result["citation_check"].checked is False  # nothing to check without retrieval
    assert router_vectors.calls == 0  # rules need no embedding


async def test_confident_general_question_skips_the_planner(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings
) -> None:
    router_vectors.vector = [0.0, 0.9, 0.3, 0.0]
    result = await graph.ainvoke({"question": "What is an API?", "user_id": "u", "connected": ["gmail"]})

    # The planner started alongside the router and was cancelled once the router decided.
    assert fake_llm.started == ["RetrievalPlan"] and fake_llm.structured == []
    assert fake_llm.tiers == ["answer"]
    assert result["plan"].route == Route.NO_RETRIEVAL
    assert result["plan_source"] == "semantic"
    assert result["route_decision"].label == G and result["route_decision"].accepted
    assert result["question_vector"] == [0.0, 0.9, 0.3, 0.0]  # kept for later steps


async def test_uncertain_question_falls_back_to_the_planner(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings
) -> None:
    router_vectors.vector = [0.0, 0.62, 0.6, 0.0]  # general by a hair: below the margin
    result = await graph.ainvoke({"question": "How is the launch going?", "user_id": "u", "connected": []})

    assert fake_llm.structured == ["RetrievalPlan"]
    assert result["route_decision"].accepted is False
    assert result["plan_source"] == "planner"
    assert result["question_vector"] == [0.0, 0.62, 0.6, 0.0]  # still kept for later steps


async def test_general_after_a_search_goes_to_the_planner(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings
) -> None:
    router_vectors.vector = [0.0, 0.9, 0.3, 0.0]
    await graph.ainvoke({"question": "and last week?", "user_id": "u", "connected": ["gmail"],
                         "previous_route": "external", "recent_messages": []})
    assert fake_llm.structured == ["RetrievalPlan"]


async def test_search_question_always_goes_to_the_planner(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings
) -> None:
    router_vectors.vector = [0.0, 0.1, 0.95, 0.0]
    result = await graph.ainvoke({"question": "Any mail from Sam?", "user_id": "u", "connected": []})

    assert fake_llm.structured == ["RetrievalPlan"]
    assert result["route_decision"].label == SEARCH


class FakeRecall:
    """Stands in for recall_memories: records (query, vector) and returns `results` in turn."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, list[float] | None]] = []
        self.results: list[list[str]] = []
        monkeypatch.setattr(retrieval, "recall_memories", self.recall)

    async def recall(self, session: Any, user_id: uuid.UUID, query: str, min_similarity: float | None = None,
                     *, query_vector: list[float] | None = None) -> list[Any]:
        self.calls.append((query, query_vector))
        texts = self.results.pop(0) if self.results else []
        return [RecalledMemory(text=t, type=MemoryType.ROLE, similarity=0.5) for t in texts]


@pytest.fixture
def fake_recall(monkeypatch: pytest.MonkeyPatch) -> FakeRecall:
    return FakeRecall(monkeypatch)


def _ask(question: str) -> dict[str, Any]:
    return {"question": question, "user_id": str(uuid.uuid4()), "connected": ["jira"]}


async def test_memory_question_recalls_with_the_routers_vector_without_the_planner(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings, fake_recall: FakeRecall
) -> None:
    router_vectors.vector = [0.0, 0.1, 0.1, 0.9]
    fake_recall.results = [["User is a PM"]]
    result = await graph.ainvoke(_ask("What is my role?"))

    assert "RetrievalPlan" not in fake_llm.structured  # started, then cancelled
    assert fake_recall.calls == [("What is my role?", [0.0, 0.1, 0.1, 0.9])]  # no second embedding
    assert router_vectors.calls == 1
    assert result["plan"].route == Route.MEMORY
    assert result["memories"] == ["[role] User is a PM"]


async def test_memories_are_recalled_while_the_planner_runs(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings, fake_recall: FakeRecall
) -> None:
    router_vectors.vector = [0.0, 0.62, 0.6, 0.0]  # undecided: the planner plans
    fake_llm.plan = RetrievalPlan(reasoning="About the user.", route=Route.MEMORY,
                                  memory_query="My project?", steps=[])
    fake_recall.results = [["User works on Project X"]]
    result = await graph.ainvoke(_ask("My project?"))

    # Recalled once, during planning, with the router's vector; memory_search did not run again.
    assert fake_recall.calls == [("My project?", [0.0, 0.62, 0.6, 0.0])]
    assert result["memories"] == ["[role] User works on Project X"]
    assert result["plan_source"] == "planner"


async def test_planners_own_memory_query_is_tried_when_the_question_found_nothing(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings, fake_recall: FakeRecall
) -> None:
    router_vectors.vector = [0.0, 0.62, 0.6, 0.0]
    fake_llm.plan = RetrievalPlan(reasoning="About the user.", route=Route.MEMORY,
                                  memory_query="user's current project", steps=[])
    fake_recall.results = [[], ["User works on Project X"]]
    result = await graph.ainvoke(_ask("How's my thing going?"))

    assert fake_recall.calls == [
        ("How's my thing going?", [0.0, 0.62, 0.6, 0.0]),  # prefetch: nothing
        ("user's current project", None),  # memory_search with the planner's query, embedded anew
    ]
    assert result["memories"] == ["[role] User works on Project X"]


async def test_prefetched_memories_are_not_used_when_the_plan_needs_none(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings, fake_recall: FakeRecall
) -> None:
    router_vectors.vector = [0.0, 0.62, 0.6, 0.0]
    fake_recall.results = [["User is a PM"]]
    result = await graph.ainvoke(_ask("What is an API?"))  # planner: no_retrieval

    assert result["plan"].route == Route.NO_RETRIEVAL
    assert "memories" not in result


async def test_a_search_only_plan_still_gets_relevant_prefetched_memories(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings, fake_recall: FakeRecall
) -> None:
    router_vectors.vector = [0.0, 0.62, 0.6, 0.0]
    fake_llm.plan = RetrievalPlan(reasoning="Search mail.", route=Route.EXTERNAL, memory_query=None,
                                  steps=[SearchStep(source=Source.JIRA, keywords=["one-to-one"], status=None,
                                                    person=None, time_range=TimeRange.ANY)])
    fake_recall.results = [["User meets Priya on Thursdays"]]
    result = await graph.ainvoke(_ask("Which day is my one-to-one?"))

    assert result["plan"].route == Route.EXTERNAL
    assert result["memories"] == ["[role] User meets Priya on Thursdays"]
    assert len(fake_recall.calls) == 1  # the prefetch only: memory_search did not run


async def test_router_failure_falls_back_to_the_planner(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings
) -> None:
    router_vectors.fail = True
    result = await graph.ainvoke({"question": "What is an API?", "user_id": "u", "connected": []})

    assert fake_llm.structured == ["RetrievalPlan"]
    assert fake_llm.tiers == ["answer"]
    assert "route_decision" not in result
    assert result["plan_source"] == "planner"


async def test_a_cancelled_turn_also_cancels_the_planner(
    fake_llm: FakeLLM, router_vectors: FakeRouterEmbeddings
) -> None:
    router_vectors.vector = [0.0, 0.62, 0.6, 0.0]  # undecided: the turn waits for the planner
    run = asyncio.create_task(graph.ainvoke({"question": "q", "user_id": "u", "connected": []}))
    for _ in range(200):  # wait (at most 2 s) until the planner is running
        if fake_llm.started:
            break
        await asyncio.sleep(0.01)
    assert fake_llm.started == ["RetrievalPlan"]
    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run
    await asyncio.sleep(0.1)
    assert fake_llm.structured == []  # the planner never finished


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
