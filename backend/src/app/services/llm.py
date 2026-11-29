"""Every text-model call goes through here (OpenAI Responses API).

Logfire gets one span per call with metadata only: call type, model, reasoning effort,
token usage, estimated cost, latency, status and errors. Prompt and response text are never
recorded: Logfire's OpenAI integration always records them, so it is not used.
"""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal, TypeVar

import logfire
from openai import AsyncOpenAI
from openai.types.responses import Response
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.turn_trace import add_llm_usage

T = TypeVar("T", bound=BaseModel)
# small_talk: the answer to a greeting or thanks; the fast model with no reasoning.
# planner: OPENAI_MODEL_PLANNER at the fast tier's effort (chosen by schema: RetrievalPlan).
Tier = Literal["fast", "answer", "small_talk", "planner"]
SMALL_TALK_EFFORT = "none"


class LLMOutputError(ValueError):
    """The model refused, returned nothing usable, or stopped early.

    A ValueError on purpose: callers already retry or fall back on ValueError (the planner
    retries, then uses its fallback plan; the citation judge marks the answer unchecked;
    queued jobs are retried).
    """


@dataclass(frozen=True)
class CallType:
    name: str
    max_output_tokens: int  # includes reasoning tokens


# Reasoning tokens count towards max_output_tokens, so answers get the most room.
_TEXT_CALLS: dict[Tier, CallType] = {
    "fast": CallType("summary", 800),
    "answer": CallType("answer", 6000),
    "small_talk": CallType("small_talk_answer", 400),
}
# Structured calls always use the FAST tier; the schema tells which step is calling.
_STRUCTURED_CALLS: dict[str, CallType] = {
    "RetrievalPlan": CallType("planner", 1200),
    "JudgeResult": CallType("citation_judge", 2000),
    "ExtractionResult": CallType("memory_extraction", 1200),
    "ConflictVerdict": CallType("memory_conflict", 300),
}
_OTHER_STRUCTURED = CallType("structured", 1500)

# USD per 1M tokens (input, cached input, output), Standard tier, from OpenAI's pricing page
# (checked 2026-11-28). Only used for the estimated cost shown in traces and scripts.
PRICES_PER_MILLION: dict[str, tuple[float, float, float]] = {
    "gpt-5.4-2026-03-05": (2.50, 0.25, 15.00),
    "gpt-5.4": (2.50, 0.25, 15.00),
    "gpt-5.4-mini-2026-03-17": (0.75, 0.075, 4.50),
    "gpt-5.4-mini": (0.75, 0.075, 4.50),
}

_tokens = logfire.metric_counter(
    "openai.tokens", unit="{token}", description="OpenAI tokens by call type, model and kind"
)


@lru_cache
def _client() -> AsyncOpenAI:
    settings = get_settings()
    return AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    reasoning_tokens: int


def usage_of(response: Response) -> Usage:
    u = response.usage
    if u is None:
        return Usage(0, 0, 0, 0)
    cached = u.input_tokens_details.cached_tokens if u.input_tokens_details else 0
    reasoning = u.output_tokens_details.reasoning_tokens if u.output_tokens_details else 0
    return Usage(u.input_tokens, cached or 0, u.output_tokens, reasoning or 0)


def estimate_cost(model: str, usage: Usage) -> float | None:
    prices = PRICES_PER_MILLION.get(model)
    if prices is None:
        return None
    price_in, price_cached, price_out = prices
    uncached = max(usage.input_tokens - usage.cached_input_tokens, 0)
    return (uncached * price_in + usage.cached_input_tokens * price_cached + usage.output_tokens * price_out) / 1e6


def _refused(response: Response) -> bool:
    for item in response.output:
        if item.type == "message":
            for part in item.content:
                if part.type == "refusal":
                    return True
    return False


def _check(response: Response) -> None:
    """Raise for anything that is not a complete, non-refused answer. Messages carry no text."""
    if response.status == "incomplete":
        reason = response.incomplete_details.reason if response.incomplete_details else "unknown"
        raise LLMOutputError(f"Model response incomplete ({reason})")
    if response.error is not None:
        raise LLMOutputError(f"Model response failed ({response.error.code})")
    if _refused(response):
        raise LLMOutputError("Model refused the request")


def _model_and_effort(tier: Tier, model: str | None) -> tuple[str, str]:
    settings = get_settings()
    if model is None:
        if tier == "answer":
            model = settings.openai_model_answer
        elif tier == "planner":
            model = settings.openai_model_planner
        else:
            model = settings.openai_model_fast
    if tier == "answer":
        effort = settings.openai_reasoning_effort_answer
    elif tier == "small_talk":
        effort = SMALL_TALK_EFFORT
    else:
        effort = settings.openai_reasoning_effort_fast
    return model, effort


def _request(call: CallType, model: str, effort: str, prompt: str, system: str | None) -> dict[str, Any]:
    request: dict[str, Any] = {
        "model": model,
        # Static system prompt first (instructions), variable content after (input),
        # so OpenAI's prompt cache can reuse the shared prefix.
        "input": prompt,
        "max_output_tokens": call.max_output_tokens,
        "reasoning": {"effort": effort},
        "store": False,
        "prompt_cache_key": f"traceback-{call.name}",
        # No temperature: reasoning models may reject it.
    }
    if system:
        request["instructions"] = system
    return request


def _record(
    span: logfire.LogfireSpan, call: CallType, model: str, response: Response, started: float
) -> None:
    """Usage, cost and latency on the span, the chat_turn totals and the token metric."""
    usage = usage_of(response)
    attributes: dict[str, Any] = {
        "response_id": response.id,
        "status": response.status,
        "input_tokens": usage.input_tokens,
        "cached_input_tokens": usage.cached_input_tokens,
        "output_tokens": usage.output_tokens,
        "reasoning_tokens": usage.reasoning_tokens,
        "latency_ms": round((time.perf_counter() - started) * 1000),
    }
    cost = estimate_cost(response.model or model, usage)
    if cost is not None:  # unknown model: leave it out rather than record a non-number
        attributes["estimated_cost_usd"] = round(cost, 8)
    span.set_attributes(attributes)
    add_llm_usage(usage.input_tokens, usage.output_tokens, usage.reasoning_tokens, cost)  # chat_turn totals
    labels = {"call_type": call.name, "model": model}
    _tokens.add(usage.input_tokens - usage.cached_input_tokens, {**labels, "kind": "input"})
    _tokens.add(usage.cached_input_tokens, {**labels, "kind": "cached_input"})
    _tokens.add(usage.output_tokens - usage.reasoning_tokens, {**labels, "kind": "output"})
    _tokens.add(usage.reasoning_tokens, {**labels, "kind": "reasoning"})


def _span(call: CallType, model: str, tier: Tier, effort: str, *, structured: bool, streamed: bool) -> Any:
    return logfire.span(
        "openai {call_type} {model}",
        call_type=call.name,
        model=model,
        tier=tier,
        reasoning_effort=effort,
        max_output_tokens=call.max_output_tokens,
        structured=structured,
        streamed=streamed,
    )


async def _call(
    call: CallType,
    tier: Tier,
    prompt: str,
    system: str | None,
    schema: type[BaseModel] | None = None,
    model: str | None = None,
) -> Response:
    model, effort = _model_and_effort(tier, model)
    request = _request(call, model, effort, prompt, system)
    with _span(call, model, tier, effort, structured=schema is not None, streamed=False) as span:
        started = time.perf_counter()
        if schema is not None:
            response: Response = await _client().responses.parse(text_format=schema, **request)
        else:
            response = await _client().responses.create(**request)
        _record(span, call, model, response, started)
        _check(response)
        return response


OnDelta = Callable[[str], Awaitable[None]]


async def _call_streaming(call: CallType, tier: Tier, prompt: str, system: str | None, on_delta: OnDelta) -> Response:
    """Like _call, but passes each piece of answer text to on_delta as it arrives.

    Refusals and incomplete answers still raise after the stream ends (the caller then
    reports a failed turn, and the client drops the partial text). A refusal's own text is
    never passed on: only output_text deltas are.
    """
    model, effort = _model_and_effort(tier, None)
    request = _request(call, model, effort, prompt, system)
    with _span(call, model, tier, effort, structured=False, streamed=True) as span:
        started = time.perf_counter()
        first_token_ms: int | None = None
        async with _client().responses.stream(**request) as stream:
            async for event in stream:
                if event.type == "response.output_text.delta" and event.delta:
                    if first_token_ms is None:
                        first_token_ms = round((time.perf_counter() - started) * 1000)
                    await on_delta(event.delta)
            response = await stream.get_final_response()
        if first_token_ms is not None:
            span.set_attribute("time_to_first_token_ms", first_token_ms)
        _record(span, call, model, response, started)
        _check(response)
        return response


async def generate(
    prompt: str, system: str | None = None, *, tier: Tier = "fast", on_delta: OnDelta | None = None
) -> str:
    """The model's text. With on_delta, the answer is streamed and each piece passed to it."""
    call = _TEXT_CALLS[tier]
    if on_delta is None:
        response = await _call(call, tier, prompt, system)
    else:
        response = await _call_streaming(call, tier, prompt, system, on_delta)
    text = response.output_text.strip()
    if not text:
        raise LLMOutputError("Model returned no text")
    return text


async def generate_structured(prompt: str, schema: type[T], system: str | None = None) -> T:
    call = _STRUCTURED_CALLS.get(schema.__name__, _OTHER_STRUCTURED)
    tier: Tier = "planner" if call.name == "planner" else "fast"
    response = await _call(call, tier, prompt, system, schema=schema)
    parsed = getattr(response, "output_parsed", None)
    if not isinstance(parsed, schema):
        raise LLMOutputError("Model returned no structured output")
    return parsed


async def generate_with_usage(
    prompt: str, system: str | None, *, tier: Tier, model: str
) -> tuple[str, Usage, str]:
    """For scripts/compare_answer_models.py: text, usage and the model that answered."""
    response = await _call(_TEXT_CALLS[tier], tier, prompt, system, model=model)
    return response.output_text.strip(), usage_of(response), response.model or model
