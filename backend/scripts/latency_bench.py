"""Reply-latency benchmark: real questions through the real turn path, as one existing user.

Each question runs through app.realtime.turn.run_turn (the WebSocket path: DB, agent, real
Gmail / Notion / Jira calls with the user's stored connections) and records, per question:
time to first token, time to answer (both from "question received", the clock chat_turn uses),
route, tokens and estimated cost. The chat_turn spans are sent to Logfire as usual
(service "latency-bench"), so the numbers can be checked there too.

Safety:
- The user is looked up by email in the database; no password or token is ever asked for.
- Every conversation it creates is titled "[bench <run id>] <type> <n>" and its id is written to
  bench/created_conversations.json before the question runs. Cleanup deletes a conversation only
  when its id is in that file AND it belongs to the user AND its title has the run's tag, so
  the user's own conversations are never touched. --cleanup removes leftovers of a crashed run.
- Follow-up jobs (memory extraction, summaries) are skipped: benchmark questions must not
  become the user's memories.
- Nothing prints or saves question or answer text: results hold timings, routes and counts.
- Refuses to run when ENVIRONMENT is production.

Questions: bench/questions.toml (git-ignored; copy scripts/bench_questions.example.toml).
Results:   bench/results-<label>-<run id>.json (git-ignored).

Usage (from backend/):
  uv run python scripts/latency_bench.py --email you@example.com --label baseline
  uv run python scripts/latency_bench.py --email you@example.com --per-type 5 --types small_talk general
  uv run python scripts/latency_bench.py --email you@example.com --cleanup
"""

import argparse
import asyncio
import json
import math
import os
import sys
import time
import tomllib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import structlog
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor
from sqlalchemy import delete, func, select, text

from app.core import turn_trace
from app.core.config import get_settings
from app.core.observability import setup_observability
from app.db.models import Conversation, User
from app.db.session import SessionLocal, engine
from app.realtime import turn
from app.services import connections, conversations
from app.services.embeddings import embed_query

try:  # not in older versions of the code: the same script also benchmarks those
    from app.agent.router import example_index
except ImportError:
    example_index = None  # type: ignore[assignment]
try:
    from app.services import search_cache
except ImportError:
    search_cache = None  # type: ignore[assignment]

BENCH_DIR = Path(__file__).resolve().parent.parent / "bench"
LEDGER = BENCH_DIR / "created_conversations.json"
TYPES = ("small_talk", "general", "tool_search")


@dataclass
class Result:
    type: str
    index: int
    outcome: str
    route: str | None
    time_to_first_token_ms: int | None
    time_to_answer_ms: int | None
    time_to_check_ms: int | None  # final citation marks (check_update), when that event exists
    time_to_done_ms: int | None
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    embedding_tokens: int
    llm_calls: int
    cost_usd: float  # chat_turn's total (calls made before the answer was sent)
    # From the OpenAI spans: every call for this question, including the follow-up check after
    # the answer. Works on older code too. The number to compare between versions.
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: float
    # Per step, from the same spans Logfire gets: total ms per span name (a step that runs
    # several times, like fetch_source, is summed; "openai answer" etc. are the model calls).
    spans_ms: dict[str, int]


# ---------- ledger: which conversations this script created ----------


def _read_ledger() -> dict[str, list[str]]:
    try:
        data = json.loads(LEDGER.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return {str(k): [str(i) for i in v] for k, v in data.items()}


def _write_ledger(ledger: dict[str, list[str]]) -> None:
    BENCH_DIR.mkdir(exist_ok=True)
    LEDGER.write_text(json.dumps(ledger, indent=2), encoding="utf-8")


def _record(run_tag: str, conversation_id: uuid.UUID) -> None:
    ledger = _read_ledger()
    ledger.setdefault(run_tag, []).append(str(conversation_id))
    _write_ledger(ledger)


async def cleanup(user_id: uuid.UUID, only_tag: str | None = None) -> int:
    """Delete the conversations in the ledger (messages cascade). All three must match: a
    recorded id, the user, and a title starting with the run's tag."""
    ledger = _read_ledger()
    deleted = 0
    for tag, ids in list(ledger.items()):
        if only_tag is not None and tag != only_tag:
            continue
        async with SessionLocal() as session:
            result = await session.execute(
                delete(Conversation).where(
                    Conversation.id.in_([uuid.UUID(i) for i in ids]),
                    Conversation.user_id == user_id,
                    Conversation.title.startswith(tag + " ", autoescape=True),
                )
            )
            await session.commit()
        deleted += result.rowcount  # type: ignore[attr-defined]
        del ledger[tag]
    _write_ledger(ledger)
    return deleted


# ---------- running questions ----------


NODE_SPANS = frozenset({
    "load_context", "route_question", "planner", "memory_search", "fetch_source", "merge_evidence",
    "rank_results", "generate_answer", "check_citations", "return_answer",
})


class SpanTimes(SpanProcessor):
    """Collects span names and durations only (never attributes) for the question running now.
    Questions run one at a time, so everything that ends in between belongs to that question."""


    def __init__(self) -> None:
        self.totals: dict[str, int] = {}
        self.usage = {"input_tokens": 0.0, "output_tokens": 0.0, "estimated_cost_usd": 0.0}

    def on_end(self, span: ReadableSpan) -> None:
        name = span.name
        attributes = span.attributes or {}
        if attributes.get("logfire.span_type") == "pending_span":
            return
        if name.startswith("openai "):
            for key in self.usage:
                value = attributes.get(key)
                if isinstance(value, int | float):
                    self.usage[key] += value
        if name == "fetch_source":
            key = f"fetch_source {(span.attributes or {}).get('source')}"  # one per source
        elif name in NODE_SPANS:
            key = name
        elif name.startswith("openai "):
            call_type = (span.attributes or {}).get("call_type") or (span.attributes or {}).get("kind")
            key = f"openai {call_type}"
        else:
            return
        if span.start_time is not None and span.end_time is not None:
            self.totals[key] = self.totals.get(key, 0) + round((span.end_time - span.start_time) / 1e6)

    def take(self) -> tuple[dict[str, int], dict[str, float]]:
        totals, self.totals = self.totals, {}
        usage, self.usage = self.usage, {key: 0.0 for key in self.usage}
        return totals, usage


SPANS = SpanTimes()


@contextmanager
def _capture_turn(store: list[turn_trace.ChatTurn]) -> Iterator[None]:
    """Keep a handle on each chat_turn so its token and cost totals can be read."""
    original = turn_trace.chat_turn

    @contextmanager
    def capturing(*args: Any, **kwargs: Any) -> Iterator[turn_trace.ChatTurn]:
        with original(*args, **kwargs) as chat_turn:
            store.append(chat_turn)
            yield chat_turn

    turn_trace.chat_turn = capturing  # type: ignore[assignment]
    try:
        yield
    finally:
        turn_trace.chat_turn = original  # type: ignore[assignment]


async def _no_followups(*args: Any, **kwargs: Any) -> None:
    """Replaces enqueue_turn_followups: no memory extraction or summary for benchmark turns."""


async def run_one(
    user_id: uuid.UUID, run_tag: str, kind: str, index: int, question: str,
    conversation_id: uuid.UUID | None = None,
) -> Result:
    """One question in a new tagged conversation, or (conversation_id) as a follow-up in one."""
    if conversation_id is None:
        conversation_id = await conversations.create_conversation(user_id, f"{run_tag} {kind} {index}")
        _record(run_tag, conversation_id)

    item = turn.QueuedAsk(turn_id=uuid.uuid4().hex, question=question, conversation_id=conversation_id)
    times: dict[str, int] = {}
    route: str | None = None
    error: str | None = None

    async def emit(event: dict[str, Any]) -> None:
        nonlocal route, error
        elapsed = round((turn_trace.now() - item.received_at) * 1000)
        kind_ = event.get("type")
        if kind_ in ("answer_delta", "answer") and "first_token" not in times:
            times["first_token"] = elapsed
        if kind_ in ("answer", "check_update", "done"):
            times.setdefault(str(kind_), elapsed)
        if kind_ == "plan":
            route = event.get("route")
        if kind_ == "error":
            error = str(event.get("code"))

    turns: list[turn_trace.ChatTurn] = []
    SPANS.take()
    with _capture_turn(turns):
        await turn.run_turn(user_id, item, emit)
    chat_turn = turns[0] if turns else None
    # Older code has no ChatTurn.usage or cost_usd: read what exists.
    usage = getattr(chat_turn, "usage", None) or getattr(chat_turn, "_usage", None) or turn_trace.TurnUsage()
    spans_ms, span_usage = SPANS.take()
    return Result(
        type=kind,
        index=index,
        outcome="answered" if "answer" in times else f"failed:{error}",
        route=route,
        time_to_first_token_ms=times.get("first_token"),
        time_to_answer_ms=times.get("answer"),
        time_to_check_ms=times.get("check_update"),
        time_to_done_ms=times.get("done"),
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        reasoning_tokens=usage.reasoning_tokens,
        embedding_tokens=usage.embedding_tokens,
        llm_calls=usage.llm_calls,
        cost_usd=round(getattr(usage, "cost_usd", 0.0), 6),
        total_input_tokens=int(span_usage["input_tokens"]),
        total_output_tokens=int(span_usage["output_tokens"]),
        total_cost_usd=round(span_usage["estimated_cost_usd"], 6),
        spans_ms=spans_ms,
    )


def percentile(values: list[int], pct: float) -> float | None:
    """Linear interpolation between closest ranks (numpy's default). With 10 values, p95 lies
    between the 9th and 10th fastest, so it is close to the maximum."""
    if not values:
        return None
    ordered = sorted(values)
    rank = (len(ordered) - 1) * pct / 100
    low, high = math.floor(rank), math.ceil(rank)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def step_medians(rows: list[Result]) -> dict[str, float | None]:
    """Median time per step across the questions where that step ran."""
    names = sorted({name for r in rows for name in r.spans_ms})
    return {name: percentile([r.spans_ms[name] for r in rows if name in r.spans_ms], 50) for name in names}


def summarize(results: list[Result]) -> dict[str, dict[str, Any]]:
    summary: dict[str, dict[str, Any]] = {}
    for kind in dict.fromkeys(r.type for r in results):  # in the order they ran
        rows = [r for r in results if r.type == kind]
        if not rows:
            continue
        ok = [r for r in rows if r.time_to_answer_ms is not None]
        ttft = [r.time_to_first_token_ms for r in ok if r.time_to_first_token_ms is not None]
        tta = [r.time_to_answer_ms for r in ok if r.time_to_answer_ms is not None]
        n = len(ok) or 1
        summary[kind] = {
            "questions": len(rows),
            "answered": len(ok),
            "routes": {route: sum(r.route == route for r in rows) for route in sorted({str(r.route) for r in rows})},
            "ttft_p50_ms": percentile(ttft, 50),
            "ttft_p95_ms": percentile(ttft, 95),
            "answer_p50_ms": percentile(tta, 50),
            "answer_p95_ms": percentile(tta, 95),
            "avg_input_tokens": round(sum(r.input_tokens for r in ok) / n),
            "avg_output_tokens": round(sum(r.output_tokens for r in ok) / n),
            "avg_reasoning_tokens": round(sum(r.reasoning_tokens for r in ok) / n),
            "avg_embedding_tokens": round(sum(r.embedding_tokens for r in ok) / n),
            "avg_llm_calls": round(sum(r.llm_calls for r in ok) / n, 2),
            "avg_cost_usd": round(sum(r.cost_usd for r in ok) / n, 6),
            "avg_total_input_tokens": round(sum(r.total_input_tokens for r in ok) / n),
            "avg_total_output_tokens": round(sum(r.total_output_tokens for r in ok) / n),
            "avg_total_cost_usd": round(sum(r.total_cost_usd for r in ok) / n, 6),
            "step_p50_ms": step_medians(ok),
        }
    return summary


def _fmt(ms: float | None) -> str:
    return "-" if ms is None else f"{ms / 1000:.2f}s"


def print_summary(summary: dict[str, dict[str, Any]]) -> None:
    print()
    print(f"{'type':<19}{'n':>4}{'TTFT p50':>10}{'TTFT p95':>10}{'ans p50':>10}{'ans p95':>10}"
          f"{'in tok':>8}{'out tok':>9}{'calls':>7}{'cost':>10}")
    for kind, s in summary.items():
        print(f"{kind:<19}{s['answered']:>2}/{s['questions']:<1}{_fmt(s['ttft_p50_ms']):>10}"
              f"{_fmt(s['ttft_p95_ms']):>10}{_fmt(s['answer_p50_ms']):>10}{_fmt(s['answer_p95_ms']):>10}"
              f"{s['avg_input_tokens']:>8}{s['avg_output_tokens']:>9}{s['avg_llm_calls']:>7}"
              f"{'$' + format(s['avg_cost_usd'], '.5f'):>10}")
        print(f"{'':<19}routes: {s['routes']}")
        steps = ", ".join(f"{name} {ms / 1000:.2f}s" for name, ms in s["step_p50_ms"].items() if ms is not None)
        print(f"{'':<19}step p50: {steps}")


def load_questions(path: Path, types: list[str], per_type: int, offset: int = 0) -> dict[str, list[str]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    questions: dict[str, list[str]] = {}
    for kind in types:
        items = [str(q).strip() for q in data.get(kind, []) if str(q).strip()]
        if len(items) < offset + per_type:
            raise SystemExit(f"{path.name}: '{kind}' has {len(items)} questions, need {offset + per_type}")
        questions[kind] = items[offset:offset + per_type]
    return questions


def _load_label(results_dir: Path, label: str) -> list[Result]:
    rows: list[Result] = []
    for path in sorted(results_dir.glob(f"results-{label}-*.json")):
        rows += [Result(**row) for row in json.loads(path.read_text(encoding="utf-8"))["results"]]
    if not rows:
        raise SystemExit(f"no results for label {label!r} in {results_dir}")
    return rows


def compare(results_dir: Path, before_label: str, after_label: str) -> int:
    """Before/after per question type, from all results files of the two labels."""
    before, after = summarize(_load_label(results_dir, before_label)), summarize(_load_label(results_dir, after_label))
    print(f"before = {before_label}, after = {after_label}; times in seconds, p50 / p95\n")
    print(f"{'type':<12}{'':<7}{'n':>4}{'first token':>17}{'full answer':>17}{'in tok':>8}{'out tok':>9}{'cost':>10}")
    for kind in before:
        for name, s in (("before", before[kind]), ("after", after.get(kind))):
            if s is None:
                continue
            print(f"{kind if name == 'before' else '':<12}{name:<7}{s['answered']:>4}"
                  f"{_fmt(s['ttft_p50_ms']):>8} /{_fmt(s['ttft_p95_ms']):>7}"
                  f"{_fmt(s['answer_p50_ms']):>8} /{_fmt(s['answer_p95_ms']):>7}"
                  f"{s['avg_total_input_tokens']:>8}{s['avg_total_output_tokens']:>9}"
                  f"{'$' + format(s['avg_total_cost_usd'], '.5f'):>10}")
    return 0


async def warm_up() -> None:
    """Open what a running API server already has open: a few pooled database connections and
    the HTTPS connection to OpenAI. Otherwise the first question of each run pays for them."""

    async def ping() -> None:
        async with SessionLocal() as session:
            await session.execute(text("select 1"))

    await asyncio.gather(*(ping() for _ in range(3)))
    await embed_query("warm-up")


def _quiet_console() -> None:
    """Keep info logs going to Logfire, but print only warnings and errors here."""
    levels = {"debug": 10, "info": 20, "warning": 30, "warn": 30, "error": 40, "exception": 40, "critical": 50}

    def drop_below_warning(logger: Any, method: str, event: dict[str, Any]) -> dict[str, Any]:
        if levels.get(method, 20) < 30:
            raise structlog.DropEvent
        return event

    processors = list(structlog.get_config()["processors"])
    processors.insert(len(processors) - 1, drop_below_warning)  # after Logfire, before the renderer
    structlog.configure(processors=processors)


async def find_user(email: str) -> uuid.UUID:
    async with SessionLocal() as session:
        user_id = (
            await session.execute(select(User.id).where(func.lower(User.email) == email.strip().lower()))
        ).scalar_one_or_none()
    if user_id is None:
        raise SystemExit("No user with that email in this database.")
    return user_id


async def main() -> int:
    parser = argparse.ArgumentParser(description="Reply-latency benchmark (dev only).")
    parser.add_argument("--email", help="the existing user to run as")
    parser.add_argument("--questions", type=Path, default=BENCH_DIR / "questions.toml")
    parser.add_argument("--per-type", type=int, default=10)
    parser.add_argument("--offset", type=int, default=0, help="skip this many questions of each type")
    parser.add_argument("--results-dir", type=Path, default=BENCH_DIR)
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"),
                        help="print before/after for two labels (all their results files) and exit")
    parser.add_argument("--types", nargs="+", choices=TYPES, default=list(TYPES))
    parser.add_argument("--label", default="run", help="name for the results file, e.g. baseline")
    parser.add_argument("--cleanup", action="store_true", help="only delete leftovers of earlier runs")
    parser.add_argument("--ask-twice", action="store_true",
                        help="ask each question again in the same conversation (reported as <type>_repeat): "
                             "measures a follow-up that can reuse cached search results")
    args = parser.parse_args()

    if args.compare:
        return compare(args.results_dir, *args.compare)
    if not args.email:
        parser.error("--email is required")
    settings = get_settings()
    if "production" in {settings.environment.strip().lower(), os.environ.get("ENV", "").strip().lower()}:
        print("refusing to run: the environment is production.")
        return 2

    setup_observability("latency-bench")
    trace.get_tracer_provider().add_span_processor(SPANS)  # type: ignore[attr-defined]
    _quiet_console()
    try:
        user_id = await find_user(args.email)
        if args.cleanup:
            print(f"Deleted {await cleanup(user_id)} benchmark conversations.")
            return 0

        questions = load_questions(args.questions, args.types, args.per_type, args.offset)
        print(f"Connected sources: {', '.join(await connections.connected_sources(user_id)) or '(none)'}")
        run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        run_tag = f"[bench {run_id}]"
        turn.enqueue_turn_followups = _no_followups  # type: ignore[assignment]
        if example_index is not None:
            await example_index()  # the API warms the router at startup; so does the benchmark
        await warm_up()

        results: list[Result] = []
        try:
            # Round-robin over the types, so slow minutes on OpenAI's side hit every type alike.
            for index in range(args.per_type):
                for kind in args.types:
                    # Fresh searches: nothing cached from an earlier question or run.
                    if search_cache is not None:
                        await search_cache.purge(user_id)
                    result = await run_one(user_id, run_tag, kind, args.offset + index + 1, questions[kind][index])
                    runs = [result]
                    if args.ask_twice:
                        conversation_id = uuid.UUID(_read_ledger()[run_tag][-1])
                        runs.append(await run_one(user_id, run_tag, f"{kind}_repeat", args.offset + index + 1,
                                                  questions[kind][index], conversation_id))
                    for r in runs:
                        results.append(r)
                        print(f"{r.type:<19} #{index + 1:<3} {r.outcome:<10} route={r.route!s:<13} "
                              f"first={_fmt(r.time_to_first_token_ms)} answer={_fmt(r.time_to_answer_ms)} "
                              f"cost=${r.cost_usd:.5f}")
        finally:
            removed = await cleanup(user_id, only_tag=run_tag)
            print(f"Deleted the {removed} conversations this run created.")

        summary = summarize(results)
        print_summary(summary)
        args.results_dir.mkdir(exist_ok=True)
        out = args.results_dir / f"results-{args.label}-{run_id}.json"
        out.write_text(
            json.dumps(
                {
                    "label": args.label,
                    "run_id": run_id,
                    "models": {
                        "fast": settings.openai_model_fast,
                        "answer": settings.openai_model_answer,
                        "effort_fast": settings.openai_reasoning_effort_fast,
                        "effort_answer": settings.openai_reasoning_effort_answer,
                    },
                    "summary": summary,
                    "results": [asdict(r) for r in results],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\nSaved {out}")
    finally:
        await engine.dispose()
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    sys.exit(asyncio.run(main()))
