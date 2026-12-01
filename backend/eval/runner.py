"""The evaluation run itself. Start it with `python -m eval.run` (which turns fixtures mode on
before the app is imported); see that module for usage and safety notes."""

import argparse
import asyncio
import json
import subprocess
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
import yaml
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import delete, text

from app.agent.citations import extract_cite_ids, split_sentences
from app.agent.evidence import Evidence
from app.agent.plan import RetrievalPlan
from app.agent.router import example_index
from app.core import turn_trace
from app.core.config import get_settings
from app.core.observability import setup_observability
from app.db.models import (
    Connection,
    ConnectionStatus,
    Memory,
    MemoryType,
    Provider,
    User,
)
from app.db.session import SessionLocal, engine
from app.realtime import turn
from app.services import conversations
from app.services.embeddings import embed_many
from app.tools import fixtures
from eval import dataset
from eval.dataset import Question
from eval.grader import DEFAULT_GRADER_EFFORT, DEFAULT_GRADER_MODEL, Grader, GraderUsage
from eval.grades import EvidenceItem, QuestionRun, Sentence, Usage
from eval.metrics import summarize
from eval.report import render, scoreboard

RESULTS_DIR = dataset.EVAL_DIR / "results"
EVAL_EMAIL_PATTERN = "eval-%@example.invalid"  # the .invalid domain can never be a real address
GRADE_CONCURRENCY = 4


class GraderSettings(BaseSettings):
    """The grader model, overridable in the environment or backend/.env (it uses OPENAI_API_KEY)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    eval_grader_model: str = DEFAULT_GRADER_MODEL
    eval_grader_effort: str = DEFAULT_GRADER_EFFORT


# ---------- OpenAI usage per question, from the app's own spans ----------


class OpenAIUsage(SpanProcessor):
    """Sums the token and cost attributes of the app's "openai ..." spans. Questions run one at
    a time, so everything that ends between two take() calls belongs to one question."""

    def __init__(self) -> None:
        self.usage = Usage()
        self.total_cost_usd = 0.0

    def on_end(self, span: ReadableSpan) -> None:
        attributes = span.attributes or {}
        if not span.name.startswith("openai ") or attributes.get("logfire.span_type") == "pending_span":
            return
        tokens = attributes.get("input_tokens")
        cost = attributes.get("estimated_cost_usd")
        if isinstance(cost, int | float):
            self.usage.cost_usd += cost
            self.total_cost_usd += cost
        if span.name.startswith("openai embedding"):
            self.usage.embedding_tokens += tokens if isinstance(tokens, int) else 0
            return
        output = attributes.get("output_tokens")
        self.usage.llm_calls += 1
        self.usage.input_tokens += tokens if isinstance(tokens, int) else 0
        self.usage.output_tokens += output if isinstance(output, int) else 0

    def take(self) -> Usage:
        usage, self.usage = self.usage, Usage()
        return usage


USAGE = OpenAIUsage()


class GraphCapture:
    """Wraps turn.run_graph to keep the agent's final state (plan, evidence, memories) and who
    made the plan; neither is in the socket events."""

    def __init__(self) -> None:
        self.result: dict[str, Any] = {}
        self.decided_by: str | None = None
        self._original = turn.run_graph

    def install(self) -> None:
        turn.run_graph = self.run_graph

    def reset(self) -> None:
        self.result, self.decided_by = {}, None

    async def run_graph(
        self,
        graph_input: dict[str, Any],
        on_plan: Callable[[RetrievalPlan, str], Awaitable[None]],
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> dict[str, Any]:
        async def plan_hook(plan: RetrievalPlan, decided_by: str) -> None:
            self.decided_by = decided_by
            await on_plan(plan, decided_by)

        self.result = await self._original(graph_input, plan_hook, on_delta)
        return self.result


CAPTURE = GraphCapture()


async def _no_followups(*args: Any, **kwargs: Any) -> None:
    """Replaces enqueue_turn_followups: no memory extraction or summaries for eval turns."""


# ---------- the throwaway user ----------


async def create_eval_user() -> uuid.UUID:
    """A new user with the three sources "connected" (placeholder rows: fixtures mode never reads
    their tokens) and the fake memories, embedded for real."""
    memories = yaml.safe_load((dataset.FIXTURES / "memories.yaml").read_text(encoding="utf-8"))
    vectors = await embed_many([m["text"] for m in memories], kind="document")
    async with SessionLocal() as session:
        user = User(email=f"eval-{uuid.uuid4().hex}@example.invalid", name="Eval user")
        session.add(user)
        await session.flush()
        for provider in Provider:
            jira = provider == Provider.JIRA
            session.add(
                Connection(
                    user_id=user.id,
                    provider=provider,
                    status=ConnectionStatus.ACTIVE,
                    account_label="fixtures",
                    access_token_enc=fixtures.FIXTURE_TOKEN,
                    site_id=fixtures.JIRA_SITE.id if jira else None,
                    site_url=fixtures.JIRA_SITE.url if jira else None,
                    site_name=fixtures.JIRA_SITE.name if jira else None,
                )
            )
        for memory, vector in zip(memories, vectors, strict=True):
            session.add(
                Memory(
                    user_id=user.id,
                    text=memory["text"],
                    type=MemoryType(memory["type"]),
                    embedding=vector,
                    source_text="eval fixtures",
                )
            )
        await session.commit()
        return user.id


async def delete_eval_users(user_id: uuid.UUID | None = None) -> int:
    """Delete eval users (one, or every leftover); their data goes with them (cascade). Only
    addresses matching eval-%@example.invalid can ever match."""
    statement = delete(User).where(User.email.like(EVAL_EMAIL_PATTERN))
    if user_id is not None:
        statement = statement.where(User.id == user_id)
    async with SessionLocal() as session:
        result = await session.execute(statement)
        await session.commit()
    return int(result.rowcount)  # type: ignore[attr-defined]


async def warm_up() -> None:
    """Open what a running API server already has open, so question 1 does not pay for it."""

    async def ping() -> None:
        async with SessionLocal() as session:
            await session.execute(text("select 1"))

    await asyncio.gather(*(ping() for _ in range(3)))
    await example_index()


# ---------- running questions ----------


def _evidence_item(e: Evidence) -> EvidenceItem:
    return EvidenceItem(
        cite_id=e.cite_id,
        ref=e.ref,
        source=e.source.value,
        title=e.title,
        author=e.author,
        date=e.timestamp.date().isoformat() if e.timestamp else None,
        snippet=e.snippet,
        url=e.url,
    )


async def run_question(user_id: uuid.UUID, conversation_id: uuid.UUID, q: Question) -> QuestionRun:
    item = turn.QueuedAsk(turn_id=uuid.uuid4().hex, question=q.question, conversation_id=conversation_id)
    seen: dict[str, Any] = {}

    async def emit(event: dict[str, Any]) -> None:
        elapsed = round((turn_trace.now() - item.received_at) * 1000)
        kind = event.get("type")
        if kind in ("answer_delta", "answer"):
            seen.setdefault("first_token_ms", elapsed)
        if kind == "answer":
            seen.update(answer_ms=elapsed, answer=event.get("answer"), check=event.get("check"))
        elif kind == "check_update":
            seen["check"] = event.get("check")
        elif kind == "error":
            seen["error"] = str(event.get("code"))

    CAPTURE.reset()
    USAGE.take()
    try:
        await turn.run_turn(user_id, item, emit)
    except Exception as exc:  # noqa: BLE001 - run_turn reports its own failures; this is a last resort
        seen["error"] = f"{type(exc).__name__}: {exc}"
    usage = USAGE.take()
    result = CAPTURE.result
    plan: RetrievalPlan | None = result.get("plan")
    answer: str | None = seen.get("answer")
    sentences = split_sentences(answer or "")
    return QuestionRun(
        id=q.id,
        category=q.category,
        question=q.question,
        conversation=q.conversation,
        answer=answer,
        error=seen.get("error") if answer is None else None,
        route=plan.route.value if plan else None,
        planned_sources=sorted({s.source.value for s in plan.steps}) if plan else [],
        plan_steps=[s.model_dump(mode="json") for s in plan.steps] if plan else [],
        decided_by=CAPTURE.decided_by,
        evidence=[_evidence_item(e) for e in result.get("ranked", [])],
        memories=list(result.get("memories", [])),
        sentences=[Sentence(n=n, text=s, cite_ids=extract_cite_ids(s)) for n, s in enumerate(sentences, start=1)],
        check=seen.get("check"),
        time_to_first_token_ms=seen.get("first_token_ms"),
        time_to_answer_ms=seen.get("answer_ms"),
        usage=usage,
    )


def _ms(value: int | None) -> str:
    return f"{value / 1000:.1f}s" if value is not None else "-"


async def run_all(groups: list[list[Question]], run_id: str) -> list[QuestionRun]:
    runs: list[QuestionRun] = []
    user_id = await create_eval_user()
    try:
        await warm_up()
        for group in groups:
            title = f"[eval {run_id}] {group[0].conversation or group[0].id}"
            conversation_id = await conversations.create_conversation(user_id, title)
            for q in group:
                run = await run_question(user_id, conversation_id, q)
                runs.append(run)
                status = "ok" if run.answer is not None else f"failed ({run.error})"
                print(
                    f"{len(runs):>3} {q.id:<12} {status:<10} route={run.route or '-':<12} "
                    f"by={run.decided_by or '-':<8} first={_ms(run.time_to_first_token_ms):>6} "
                    f"answer={_ms(run.time_to_answer_ms):>6} cost=${run.usage.cost_usd:.4f}",
                    flush=True,
                )
    finally:
        removed = await delete_eval_users(user_id)
        print(f"Deleted the eval user ({removed} row, with its conversations and memories).")
    return runs


# ---------- grading ----------


async def grade_all(grader: Grader, questions: list[Question], runs: list[QuestionRun]) -> None:
    by_id = {q.id: q for q in questions}
    sem = asyncio.Semaphore(GRADE_CONCURRENCY)
    done = 0

    async def one(run: QuestionRun, history: list[QuestionRun]) -> None:
        nonlocal done
        if run.answer is None:
            return
        async with sem:
            try:
                run.grade, run.grader_model = await grader.grade(by_id[run.id], run, history)
                run.grade_error = None
            except Exception as exc:  # noqa: BLE001 - recorded with the question; the others still get graded
                run.grade, run.grade_error = None, f"{type(exc).__name__}: {exc}"
        done += 1
        print(f"graded {done}: {run.id}{'' if run.grade else ' (' + str(run.grade_error) + ')'}", flush=True)

    tasks = []
    for n, run in enumerate(runs):
        history = [r for r in runs[:n] if run.conversation and r.conversation == run.conversation]
        tasks.append(one(run, history))
    await asyncio.gather(*tasks)


# ---------- output ----------


def _commit() -> str:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, check=True).stdout
        return sha + ("+changes" if dirty.strip() else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def build_meta(
    run_id: str, runs: list[QuestionRun], grader_usage: GraderUsage, openai_cost: float, grader: "Grader | None"
) -> dict[str, Any]:
    settings = get_settings()
    return {
        "run_id": run_id,
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "commit": _commit(),
        "models": {
            "answer": settings.openai_model_answer,
            "planner": settings.openai_model_planner,
            "fast": settings.openai_model_fast,
            "effort_answer": settings.openai_reasoning_effort_answer,
            "effort_fast": settings.openai_reasoning_effort_fast,
        },
        "grader_models": sorted({r.grader_model for r in runs if r.grader_model}),
        "grader_effort": grader.effort if grader else None,
        "openai_cost_usd": round(openai_cost, 6),
        "grader_cost_usd": round(grader_usage.cost_usd, 6),
        "grader_calls": grader_usage.calls,
        "grader_input_tokens": grader_usage.input_tokens,
        "grader_output_tokens": grader_usage.output_tokens,
    }


def write_results(
    out_dir: Path, questions: list[Question], runs: list[QuestionRun], meta: dict[str, Any], *, latest: bool
) -> str:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps({"meta": meta, "runs": [r.model_dump(mode="json") for r in runs]}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    with (out_dir / "grades.jsonl").open("w", encoding="utf-8") as f:
        for r in runs:
            record = {
                "id": r.id,
                "question": r.question,
                "grader_model": r.grader_model,
                "grade_error": r.grade_error,
                "grade": r.grade.model_dump(mode="json") if r.grade else None,
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    summary = render(questions, runs, meta)
    (out_dir / "summary.md").write_text(summary, encoding="utf-8")
    if latest:  # only a run of the whole question set replaces latest.md
        (RESULTS_DIR / "latest.md").write_text(summary, encoding="utf-8")
    return summary


def _quiet_console() -> None:
    """Print only warnings and errors from the app while the evaluation runs."""
    levels = {"debug": 10, "info": 20, "warning": 30, "warn": 30, "error": 40, "exception": 40, "critical": 50}

    def drop_below_warning(logger: Any, method: str, event: dict[str, Any]) -> dict[str, Any]:
        if levels.get(method, 20) < 30:
            raise structlog.DropEvent
        return event

    processors = list(structlog.get_config()["processors"])
    processors.insert(len(processors) - 1, drop_below_warning)
    structlog.configure(processors=processors)


async def amain(args: argparse.Namespace) -> int:
    if args.cleanup:
        try:
            print(f"Deleted {await delete_eval_users()} leftover eval users.")
        finally:
            await engine.dispose()
        return 0

    questions = dataset.load_questions()
    problems = dataset.problems(questions)
    if problems:
        print("The question set is inconsistent:\n" + "\n".join(f"- {p}" for p in problems))
        return 1

    grader: Grader | None = None
    if not args.no_grade:
        grader_settings = GraderSettings()
        grader = Grader(
            get_settings().openai_api_key.get_secret_value(),
            model=grader_settings.eval_grader_model,
            effort=grader_settings.eval_grader_effort,
        )

    if args.regrade:
        out_dir = Path(args.regrade)
        data = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
        runs = [QuestionRun.model_validate(r) for r in data["runs"]]
        openai_cost = float(data["meta"].get("openai_cost_usd", 0.0))
        run_id = str(data["meta"]["run_id"])
    else:
        groups = dataset.conversations(questions)
        if args.only:
            wanted = set(args.only)
            unknown = wanted - {q.id for q in questions}
            if unknown:
                print(f"Unknown question ids: {', '.join(sorted(unknown))}")
                return 2
            groups = [g for g in groups if wanted & {q.id for q in g}]
        run_id = time.strftime("%Y%m%d-%H%M%S")
        out_dir = RESULTS_DIR / run_id
        setup_observability("traceback-eval")
        trace.get_tracer_provider().add_span_processor(USAGE)  # type: ignore[attr-defined]
        _quiet_console()
        turn.enqueue_turn_followups = _no_followups  # type: ignore[assignment]
        CAPTURE.install()
        print(f"Running {sum(len(g) for g in groups)} questions ({len(groups)} conversations), one at a time.")
        try:
            runs = await run_all(groups, run_id)
        finally:
            await engine.dispose()
        openai_cost = USAGE.total_cost_usd
        # Saved before grading, so a grading failure never loses the answers.
        write_results(out_dir, questions, runs, build_meta(run_id, runs, GraderUsage(), openai_cost, None), latest=False)

    usage = GraderUsage()
    if grader is not None:
        print(f"Grading {sum(r.answer is not None for r in runs)} answers with {grader.model} (effort {grader.effort})...")
        await grade_all(grader, questions, runs)
        usage = grader.usage
    meta = build_meta(run_id, runs, usage, openai_cost, grader)
    write_results(out_dir, questions, runs, meta, latest=len(runs) == len(questions))

    print()
    print(scoreboard(summarize(questions, runs)))
    print()
    print(f"OpenAI cost, the app:    ${meta['openai_cost_usd']:.4f}")
    print(f"OpenAI cost, the grader: ${meta['grader_cost_usd']:.4f}")
    print(f"Details and the reason for every failed question: {out_dir / 'summary.md'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.run", description="Traceback evaluation (fake workspace).")
    parser.add_argument("--only", nargs="+", metavar="ID", help="run only these questions (whole conversations)")
    parser.add_argument("--no-grade", action="store_true", help="skip grading (no grader calls)")
    parser.add_argument("--regrade", metavar="RUN_DIR", help="grade the answers of an earlier run again")
    parser.add_argument("--cleanup", action="store_true", help="delete eval users left by a crashed run")
    args = parser.parse_args()
    if sys.platform == "win32":  # psycopg's async mode needs the selector event loop on Windows
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined]
    return asyncio.run(amain(args))
