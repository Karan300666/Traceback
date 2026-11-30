"""OpenAI calls: right model and settings per call type, errors raised, no text in traces."""

import json
from types import SimpleNamespace
from typing import Any

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.agent import citations
from app.agent.citations import JudgeResult
from app.agent.evidence import Evidence
from app.agent.nodes import planner
from app.agent.plan import RetrievalPlan, Route, Source
from app.core.config import get_settings
from app.db.models import EMBEDDING_DIMENSIONS
from app.services import embeddings, llm

MARKER = "Quokkamarmalade"  # appears only in prompts; must never reach a span


def _usage(inp: int = 120, cached: int = 100, out: int = 40, reasoning: int = 10) -> SimpleNamespace:
    return SimpleNamespace(
        input_tokens=inp,
        input_tokens_details=SimpleNamespace(cached_tokens=cached),
        output_tokens=out,
        output_tokens_details=SimpleNamespace(reasoning_tokens=reasoning),
    )


def _response(text: str = "ok", parsed: Any = None, status: str = "completed", refusal: bool = False,
              incomplete_reason: str | None = None) -> SimpleNamespace:
    part = SimpleNamespace(type="refusal", refusal="no") if refusal else SimpleNamespace(type="output_text", text=text)
    return SimpleNamespace(
        id="resp_test", model="served-model", status=status, error=None,
        incomplete_details=SimpleNamespace(reason=incomplete_reason) if incomplete_reason else None,
        output=[SimpleNamespace(type="message", content=[part])],
        output_text="" if refusal else text, output_parsed=parsed, usage=_usage(),
    )


class FakeStream:
    """responses.stream(): text deltas (plus an event that is not text), then the final response."""

    def __init__(self, pieces: list[str], final: SimpleNamespace) -> None:
        self.pieces, self.final = pieces, final

    async def __aenter__(self) -> "FakeStream":  # noqa: PYI034
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def __aiter__(self) -> Any:
        yield SimpleNamespace(type="response.created")
        for piece in self.pieces:
            yield SimpleNamespace(type="response.output_text.delta", delta=piece)

    async def get_final_response(self) -> SimpleNamespace:
        return self.final


class FakeClient:
    def __init__(self, response: SimpleNamespace | None = None, vector_size: int = EMBEDDING_DIMENSIONS) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.response = response or _response()
        self.stream_pieces: list[str] = ["o", "k"]
        self.vector_size = vector_size
        outer = self

        class Responses:
            async def create(self, **kwargs: Any) -> SimpleNamespace:
                outer.calls.append(("create", kwargs))
                return outer.response

            async def parse(self, **kwargs: Any) -> SimpleNamespace:
                outer.calls.append(("parse", kwargs))
                return outer.response

            def stream(self, **kwargs: Any) -> "FakeStream":
                outer.calls.append(("stream", kwargs))
                return FakeStream(outer.stream_pieces, outer.response)

        class Embeddings:
            async def create(self, **kwargs: Any) -> SimpleNamespace:
                outer.calls.append(("embed", kwargs))
                inputs = kwargs["input"]
                # Returned in reverse order: the client must sort by index.
                data = [
                    SimpleNamespace(index=i, embedding=[0.1 + i] * outer.vector_size)
                    for i in range(len(inputs))
                ][::-1]
                return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=7))

        self.responses = Responses()
        self.embeddings = Embeddings()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    client = FakeClient()
    monkeypatch.setattr(llm, "_client", lambda: client)
    monkeypatch.setattr(embeddings, "_client", lambda: client)
    return client


def _plan() -> RetrievalPlan:
    return RetrievalPlan(reasoning="r", route=Route.NO_RETRIEVAL, memory_query=None, steps=[])


# ---------- what is sent ----------


async def test_fast_tier_uses_fast_model_lowest_effort_and_no_temperature(fake: FakeClient) -> None:
    assert await llm.generate("variable part", system="static rules") == "ok"
    kind, sent = fake.calls[0]
    settings = get_settings()
    assert kind == "create"
    assert sent["model"] == settings.openai_model_fast
    assert sent["reasoning"] == {"effort": settings.openai_reasoning_effort_fast}
    assert "temperature" not in sent
    # Static prompt first (instructions), variable content after (input), for prompt caching.
    assert sent["instructions"] == "static rules"
    assert sent["input"] == "variable part"
    assert sent["store"] is False
    assert sent["prompt_cache_key"] == "traceback-summary"
    assert sent["max_output_tokens"] == 800


async def test_answer_tier_uses_answer_model_and_larger_limit(fake: FakeClient) -> None:
    await llm.generate("q", system="s", tier="answer")
    _, sent = fake.calls[0]
    settings = get_settings()
    assert sent["model"] == settings.openai_model_answer
    assert sent["reasoning"] == {"effort": settings.openai_reasoning_effort_answer}
    assert sent["max_output_tokens"] == 6000
    assert sent["prompt_cache_key"] == "traceback-answer"


async def test_structured_call_type_comes_from_the_schema(fake: FakeClient) -> None:
    fake.response = _response(parsed=_plan())
    plan = await llm.generate_structured("q", RetrievalPlan, system="s")
    kind, sent = fake.calls[0]
    assert kind == "parse"
    assert plan.route == Route.NO_RETRIEVAL
    assert sent["text_format"] is RetrievalPlan
    assert sent["model"] == get_settings().openai_model_planner
    assert sent["prompt_cache_key"] == "traceback-planner"
    assert sent["max_output_tokens"] == 1200
    assert "temperature" not in sent


async def test_planner_model_is_its_own_setting(fake: FakeClient, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_model_planner", "planner-model")
    fake.response = _response(parsed=_plan())
    await llm.generate_structured("q", RetrievalPlan, system="s")
    fake.response = _response(parsed=JudgeResult(verdicts=[]))
    await llm.generate_structured("q", JudgeResult, system="s")

    (_, planner_call), (_, judge_call) = fake.calls
    assert planner_call["model"] == "planner-model"
    assert planner_call["reasoning"] == {"effort": settings.openai_reasoning_effort_fast}
    assert judge_call["model"] == settings.openai_model_fast  # other FAST calls are unchanged


# ---------- errors are raised (as ValueError) ----------


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (_response(refusal=True), "refused"),
        (_response(status="incomplete", incomplete_reason="max_output_tokens"), "max_output_tokens"),
        (_response(text="   "), "no text"),
    ],
)
async def test_bad_text_responses_raise(fake: FakeClient, response: SimpleNamespace, message: str) -> None:
    fake.response = response
    with pytest.raises(llm.LLMOutputError, match=message):
        await llm.generate("q")


async def test_empty_or_refused_structured_output_raises(fake: FakeClient) -> None:
    fake.response = _response(parsed=None)
    with pytest.raises(llm.LLMOutputError, match="no structured output"):
        await llm.generate_structured("q", RetrievalPlan)
    fake.response = _response(parsed=None, refusal=True)
    with pytest.raises(llm.LLMOutputError, match="refused"):
        await llm.generate_structured("q", RetrievalPlan)
    assert issubclass(llm.LLMOutputError, ValueError)


async def test_planner_still_falls_back_when_the_model_refuses(fake: FakeClient) -> None:
    fake.response = _response(parsed=None, refusal=True)
    plan = await planner.plan_question(
        question="Any update?", summary=None, recent_messages=[], connected={Source.GMAIL}
    )
    assert plan.reasoning.startswith("Fallback plan")
    assert [c[0] for c in fake.calls] == ["parse", "parse"]  # retried once, then fell back


async def test_citation_judge_marks_unchecked_when_the_model_fails(fake: FakeClient) -> None:
    fake.response = _response(parsed=None)
    evidence = Evidence(ref="gmail:1", source=Source.GMAIL, title="t", snippet="s", url="https://x",
                        author=None, timestamp=None, cite_id="GMAIL-1")
    quick = citations.quick_check(["A claim. [GMAIL-1]"], [evidence], [])
    assert quick.pending  # the cited sentence needs the follow-up check

    # No stored vector for GMAIL-1: borderline, so the judge is asked, and it fails.
    result = await citations.final_check(quick, [evidence], [], {})

    assert result.checked is False and result.pending is False
    assert result.sentences[0].verified  # no mark without a verdict


# ---------- embeddings ----------


async def test_embeddings_use_text_embedding_3_small_at_1536(fake: FakeClient) -> None:
    vector = await embeddings.embed_query("hello")
    _, sent = fake.calls[0]
    assert sent == {"model": "text-embedding-3-small", "input": ["hello"], "dimensions": 1536}
    assert len(vector) == EMBEDDING_DIMENSIONS


async def test_embed_many_is_one_call_in_input_order(fake: FakeClient) -> None:
    vectors = await embeddings.embed_many(["a", "b", "c"])

    assert [name for name, _ in fake.calls] == ["embed"]
    assert fake.calls[0][1]["input"] == ["a", "b", "c"]
    assert [v[0] for v in vectors] == pytest.approx([0.1, 1.1, 2.1])
    assert await embeddings.embed_many([]) == []
    assert len(fake.calls) == 1  # nothing to embed: no call


async def test_wrong_embedding_size_raises(fake: FakeClient) -> None:
    fake.vector_size = 3
    with pytest.raises(ValueError, match="wrong size"):
        await embeddings.embed_document("hello")


# ---------- Logfire: metadata only ----------


async def test_spans_record_usage_but_never_text(fake: FakeClient) -> None:
    exporter = InMemorySpanExporter()
    trace.get_tracer_provider().add_span_processor(SimpleSpanProcessor(exporter))  # type: ignore[attr-defined]
    fake.response = _response(text=f"answer mentioning {MARKER}", parsed=_plan())
    fake.response.model = "gpt-5.4-2026-03-05"  # priced model

    await llm.generate(f"question about {MARKER}", system=f"rules {MARKER}", tier="answer")
    fake.response.model = "some-unpriced-model"
    await llm.generate_structured(f"plan {MARKER}", RetrievalPlan, system="s")
    await embeddings.embed_document(f"doc {MARKER}")

    spans = [s for s in exporter.get_finished_spans() if s.name.startswith("openai")]
    assert len(spans) == 3
    by_type = {(s.attributes or {}).get("call_type"): dict(s.attributes or {}) for s in spans}
    answer = by_type["answer"]
    assert answer["input_tokens"] == 120
    assert answer["cached_input_tokens"] == 100
    assert answer["reasoning_tokens"] == 10
    # 20 uncached x $2.50 + 100 cached x $0.25 + 40 out x $15.00, per million tokens
    assert answer["estimated_cost_usd"] == pytest.approx(0.000675)
    assert "estimated_cost_usd" not in by_type["planner"]  # unknown price: omitted, not "null"
    everything = json.dumps(
        [{"name": s.name, "attrs": {k: str(v) for k, v in (s.attributes or {}).items()},
          "events": [str(e.attributes) for e in s.events]} for s in exporter.get_finished_spans()]
    )
    assert MARKER not in everything


# ---------- streaming ----------


async def test_streamed_answer_passes_each_piece_and_returns_the_full_text(fake: FakeClient) -> None:
    fake.response = _response(text="Project X launches Friday.")
    fake.stream_pieces = ["Project X ", "launches ", "Friday."]
    pieces: list[str] = []

    async def on_delta(text: str) -> None:
        pieces.append(text)

    answer = await llm.generate("q", system="s", tier="answer", on_delta=on_delta)

    assert pieces == ["Project X ", "launches ", "Friday."]
    assert answer == "Project X launches Friday."
    kind, sent = fake.calls[0]
    assert kind == "stream"
    assert sent["model"] == get_settings().openai_model_answer and "temperature" not in sent


async def test_streamed_refusal_or_cut_off_answer_still_raises(fake: FakeClient) -> None:
    async def ignore(text: str) -> None:
        pass

    fake.response = _response(status="incomplete", incomplete_reason="max_output_tokens")
    with pytest.raises(llm.LLMOutputError, match="max_output_tokens"):
        await llm.generate("q", tier="answer", on_delta=ignore)
    fake.response = _response(refusal=True)
    with pytest.raises(llm.LLMOutputError, match="refused"):
        await llm.generate("q", tier="answer", on_delta=ignore)


async def test_streamed_call_records_usage_and_first_token_time_but_no_text(fake: FakeClient) -> None:
    exporter = InMemorySpanExporter()
    trace.get_tracer_provider().add_span_processor(SimpleSpanProcessor(exporter))  # type: ignore[attr-defined]
    fake.response = _response(text=f"answer {MARKER}")
    fake.response.model = "gpt-5.4-2026-03-05"
    fake.stream_pieces = ["answer ", MARKER]

    async def ignore(text: str) -> None:
        pass

    await llm.generate(f"question {MARKER}", system="s", tier="answer", on_delta=ignore)

    (span,) = [s for s in exporter.get_finished_spans() if s.name.startswith("openai")]
    attrs = dict(span.attributes or {})
    assert attrs["streamed"] is True
    assert attrs["input_tokens"] == 120 and float(attrs["estimated_cost_usd"]) > 0  # type: ignore[arg-type]
    assert 0 <= int(attrs["time_to_first_token_ms"]) <= int(attrs["latency_ms"])  # type: ignore[arg-type]
    assert MARKER not in json.dumps({k: str(v) for k, v in attrs.items()})
