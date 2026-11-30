"""Latency tracing for one question: the "chat_turn" span.

The span covers the time from receiving the question until the answer is sent, and records
ids, route, sources, counts, token totals, timings and an outcome. It never records the
question, the answer or any other message text.

WebSocket turns start a trace of their own (linked to the connection span, not nested in it).
Otherwise every question would sit inside the long connection trace, which stays open until
the socket closes.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal

import logfire
from opentelemetry import context as otel_context
from opentelemetry import trace

Outcome = Literal["answered", "failed", "rate_limited"]
Transport = Literal["websocket", "http"]

SPAN_NAME = "chat_turn"


@dataclass
class TurnUsage:
    """Token totals for every OpenAI call made while answering one question."""

    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    embedding_tokens: int = 0
    llm_calls: int = 0
    # Sum of the per-call estimates (models without a known price add nothing).
    cost_usd: float = 0.0


# Set for the duration of a turn. LangGraph runs nodes in tasks with a copy of the context; the
# copy still points at the same TurnUsage object, so calls made inside nodes add to it.
_usage: ContextVar[TurnUsage | None] = ContextVar("turn_usage", default=None)


def add_llm_usage(
    input_tokens: int, output_tokens: int, reasoning_tokens: int, cost_usd: float | None = None
) -> None:
    usage = _usage.get()
    if usage is not None:
        usage.input_tokens += input_tokens
        usage.output_tokens += output_tokens
        usage.reasoning_tokens += reasoning_tokens
        usage.llm_calls += 1
        usage.cost_usd += cost_usd or 0.0


def add_embedding_tokens(tokens: int, cost_usd: float = 0.0) -> None:
    usage = _usage.get()
    if usage is not None:
        usage.embedding_tokens += tokens
        usage.cost_usd += cost_usd


def now() -> float:
    """Timestamp for "question received"; pass it to chat_turn()."""
    return time.perf_counter()


class ChatTurn:
    def __init__(self, span: logfire.LogfireSpan, received_at: float, usage: TurnUsage) -> None:
        self._span = span
        self._received_at = received_at
        self._usage = usage
        self.outcome: Outcome | None = None

    @property
    def usage(self) -> TurnUsage:
        """Token and cost totals so far (read by scripts/latency_bench.py)."""
        return self._usage

    def _elapsed_ms(self) -> int:
        return round((time.perf_counter() - self._received_at) * 1000)

    def conversation(self, conversation_id: str) -> None:
        self._span.set_attribute("conversation_id", conversation_id)

    def plan_sent(self, route: str, sources: list[str], decided_by: str = "planner") -> None:
        """decided_by: "planner", or the router method that skipped it ("rule", "semantic")."""
        self._span.set_attributes(
            {
                "time_to_plan_ms": self._elapsed_ms(),
                "route": route,
                "planned_sources": sorted(set(sources)),
                "route_decided_by": decided_by,
            }
        )

    def span_context(self) -> trace.SpanContext | None:
        """For linking work done after the answer (its own trace) back to this turn."""
        return self._span.get_span_context()

    def first_token_sent(self) -> None:
        """The first piece of the answer went out (streamed turns only)."""
        self._span.set_attribute("time_to_first_token_ms", self._elapsed_ms())

    def answer_sent(self, evidence_count: int, memory_count: int) -> None:
        self.outcome = "answered"
        self._span.set_attributes(
            {
                "time_to_answer_ms": self._elapsed_ms(),
                "evidence_count": evidence_count,
                "memory_count": memory_count,
                "outcome": "answered",
            }
        )

    def failed(self, outcome: Outcome, error_code: str) -> None:
        self.outcome = outcome
        self._span.set_attributes({"outcome": outcome, "error_code": error_code})
        self._span.set_level("warning" if outcome == "rate_limited" else "error")

    def _close(self) -> None:
        u = self._usage
        self._span.set_attributes(
            {
                "input_tokens": u.input_tokens,
                "output_tokens": u.output_tokens,
                "reasoning_tokens": u.reasoning_tokens,
                "embedding_tokens": u.embedding_tokens,
                "llm_calls": u.llm_calls,
                "estimated_cost_usd": round(u.cost_usd, 8),
            }
        )
        if self.outcome is None:  # ended without an answer or a recorded failure
            self.failed("failed", "no_answer")


@contextmanager
def chat_turn(
    turn_id: str,
    transport: Transport,
    received_at: float,
    *,
    new_trace: bool = False,
) -> Iterator[ChatTurn]:
    """Open the chat_turn span. Leave the `with` block right after the answer is sent.

    new_trace=True starts a separate trace linked to the current span (the WebSocket
    connection), so the turn is not a child of a span that lives as long as the socket.
    """
    links: list[tuple[trace.SpanContext, dict[str, str]]] = []
    detach_token = None
    if new_trace:
        parent = trace.get_current_span().get_span_context()
        if parent.is_valid:
            links.append((parent, {"link.reason": "websocket_connection"}))
        detach_token = otel_context.attach(otel_context.Context())  # no parent: a new trace

    usage = TurnUsage()
    usage_token = _usage.set(usage)
    try:
        with logfire.span(
            SPAN_NAME, _span_name=SPAN_NAME, _links=links, turn_id=turn_id, transport=transport
        ) as span:
            turn = ChatTurn(span, received_at, usage)
            try:
                yield turn
            except Exception as exc:
                if turn.outcome is None:
                    turn.failed(outcome_for(exc), type(exc).__name__)
                raise
            finally:
                turn._close()
    finally:
        _usage.reset(usage_token)
        if detach_token is not None:
            otel_context.detach(detach_token)


def outcome_for(exc: BaseException) -> Outcome:
    """rate_limited when OpenAI (or our own limiter) refused because of a rate limit."""
    seen: BaseException | None = exc
    for _ in range(10):  # bounded: exception chains can loop
        if seen is None:
            break
        if type(seen).__name__ == "RateLimitError" or getattr(seen, "status_code", None) == 429:
            return "rate_limited"
        seen = seen.__cause__ or seen.__context__
    return "failed"


def record_rate_limited(turn_id: str, transport: Transport, *, new_trace: bool = False) -> None:
    """A question refused by our own rate limit: a zero-length chat_turn, so it is still counted."""
    with chat_turn(turn_id, transport, now(), new_trace=new_trace) as turn:
        turn.failed("rate_limited", "rate_limited")


@contextmanager
def followup_span(name: str, link: trace.SpanContext | None, **attributes: Any) -> Iterator[logfire.LogfireSpan]:
    """Work done after the answer was sent (the follow-up citation check): a trace of its own,
    linked to the chat_turn it belongs to, so it never adds to the reply time."""
    links = [(link, {"link.reason": "after_answer"})] if link is not None and link.is_valid else []
    token = otel_context.attach(otel_context.Context())
    try:
        with logfire.span(name, _span_name=name, _links=links, **attributes) as span:
            yield span
    finally:
        otel_context.detach(token)

