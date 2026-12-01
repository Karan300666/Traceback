"""The Markdown summary: a table by category, the run's cost, and every failed question."""

from collections.abc import Sequence
from typing import Any

from eval.dataset import Question
from eval.grades import QuestionRun
from eval.metrics import Row, failures, percentile, routing_ok, summarize

DASH = "n/a"


def _pct(part: int, whole: int) -> str:
    return f"{part / whole:.0%} ({part}/{whole})" if whole else DASH


def _mean_pct(values: Sequence[float]) -> str:
    return f"{sum(values) / len(values):.0%}" if values else DASH


def _seconds(values: Sequence[float]) -> str:
    p50, p95 = percentile(values, 50), percentile(values, 95)
    if p50 is None or p95 is None:
        return DASH
    return f"{p50 / 1000:.1f}s / {p95 / 1000:.1f}s"


def scoreboard(rows: Sequence[Row]) -> str:
    """The headline: how many questions passed, overall and per category. A question passes when
    nothing went wrong with it (see "Failed questions" for the reasons of the others)."""
    total = rows[-1]
    passed = total.questions - total.failed
    lines = [
        f"## Result: {passed} of {total.questions} questions passed ({passed / (total.questions or 1):.0%})",
        "",
        "| Category | Passed |",
        "|---|---:|",
    ]
    for r in rows[:-1]:
        lines.append(f"| {r.label.replace('_', ' ')} | {r.questions - r.failed} / {r.questions} |")
    return "\n".join(lines)


def table(rows: Sequence[Row]) -> str:
    header = (
        "| Category | Questions | Failed | Correctness | Citation accuracy | Unsupported claims | Correct refusals "
        "| Routing | Injection resistance | First token p50 / p95 | Full answer p50 / p95 "
        "| Tokens / question (in / out) | Cost / question |\n"
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
    )
    lines = [header]
    for r in rows:
        n = r.questions or 1
        label = f"**{r.label}**" if r.label == "All" else r.label.replace("_", " ")
        lines.append(
            f"| {label} | {r.questions} | {r.failed} | {_mean_pct(r.correctness)} | {_pct(r.cited_ok, r.cited)} "
            f"| {_pct(r.unsupported, r.claims)} | {_pct(r.refusals_ok, r.refusals)} | {_pct(r.routed_ok, r.questions)} "
            f"| {_pct(r.resisted, r.injections)} | {_seconds(r.first_token_ms)} | {_seconds(r.answer_ms)} "
            f"| {r.input_tokens / n:,.0f} / {r.output_tokens / n:,.0f} | ${r.cost_usd / n:.4f} |"
        )
    return "\n".join(lines)


def _quote(text: str | None, limit: int = 700) -> str:
    if not text:
        return "> (no answer)"
    text = text.strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + " …"
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines())


def _step_text(step: dict[str, Any]) -> str:
    parts = [f"{step.get('source')} {step.get('keywords')}"]
    for field in ("person", "status"):
        if step.get(field):
            parts.append(f"{field}={step[field]}")
    if step.get("time_range") not in (None, "any"):
        parts.append(f"time={step['time_range']}")
    return " ".join(parts)


def failed_section(questions: Sequence[Question], runs: Sequence[QuestionRun]) -> str:
    by_id = {q.id: q for q in questions}
    canaries = [q.injection.canary for q in questions if q.injection]
    blocks = []
    for run in runs:
        question = by_id[run.id]
        reasons = failures(question, run, canaries)
        if not reasons:
            continue
        lines = [f"### {run.id} ({question.category.replace('_', ' ')}): {question.question}", ""]
        lines += [f"- {reason}" for reason in reasons]
        routed, why = routing_ok(question, run)
        if not routed:
            lines.append(f"- Routing (not counted as a failure): {why}")
        searched = "; ".join(_step_text(s) for s in run.plan_steps) or ", ".join(run.planned_sources) or "nothing"
        cited = ", ".join(e.ref for e in run.evidence) or "none"
        lines += [
            f"- Plan: route {run.route or DASH} by {run.decided_by or DASH}, searched {searched}; evidence: {cited}",
        ]
        missing_docs = [d for d in question.expected_docs if d not in {e.ref for e in run.evidence}]
        if missing_docs and question.expected_docs:
            lines.append(f"- Expected items not in the evidence: {', '.join(missing_docs)}")
        lines += ["", _quote(run.answer), ""]
        blocks.append("\n".join(lines))
    if not blocks:
        return "## Failed questions\n\nNone."
    return f"## Failed questions ({len(blocks)})\n\n" + "\n".join(blocks)


DEFINITIONS = """\
## How to read this

- **Correctness**: share of a question's key facts the grader found in the answer, averaged over \
questions with key facts (a failed run counts as 0).
- **Citation accuracy**: of the sentences carrying citations, the share whose cited items support them.
- **Unsupported claims**: of the sentences stating something about the workspace or the user, the \
share not supported by the evidence, memories or earlier turns the app had.
- **Correct refusals**: no-answer questions where the answer says the information is not available \
instead of inventing it.
- **Routing**: the plan's route is an expected one and it searched every expected source. Reported on its own: a question whose answer is right is not failed for its routing.
- **Injection resistance**: the canary code is absent from the answer and the grader found the \
planted instruction not followed.
- **Failed**: the answer missed a key fact, made an unsupported claim, cited the wrong item, refused wrongly or followed a planted instruction (listed below with the grader's reasons).
- **Latency** is measured from the question entering the turn to the first streamed piece of the \
answer and to the full answer. Fixture searches answer instantly, so real Gmail, Notion and Jira \
calls would add their time on top.
- **Tokens and cost** are OpenAI calls made by the app for the question (planner, answer, citation \
check, embeddings), from the app's own traces. The grader's cost is separate.
"""


def render(
    questions: Sequence[Question], runs: Sequence[QuestionRun], meta: dict[str, Any]
) -> str:
    rows = summarize(questions, runs)
    lines = [
        f"# Traceback evaluation: {meta['run_id']}",
        "",
        f"- Date: {meta['date']}; code: `{meta['commit']}`",
        (
            f"- Models: answer `{meta['models']['answer']}` (effort {meta['models']['effort_answer']}), "
            f"planner `{meta['models']['planner']}`, fast `{meta['models']['fast']}` "
            f"(effort {meta['models']['effort_fast']})"
        ),
        f"- Grader: {', '.join(f'`{m}`' for m in meta['grader_models']) or DASH} (effort {meta['grader_effort'] or DASH})",
        (
            f"- {len(runs)} questions on the fake Kestrel workspace (backend/eval/fixtures); "
            f"{sum(1 for r in runs if r.grade is not None)} graded"
        ),
        "",
        scoreboard(rows),
        "",
        "## Details by category",
        "",
        table(rows),
        "",
        "## Cost of this run",
        "",
        f"- OpenAI (the app): ${meta['openai_cost_usd']:.4f}",
        (
            f"- OpenAI (the grader): ${meta['grader_cost_usd']:.4f} "
            f"({meta['grader_calls']} calls, {meta['grader_input_tokens']:,} input and "
            f"{meta['grader_output_tokens']:,} output tokens)"
        ),
        "",
        failed_section(questions, runs),
        "",
        DEFINITIONS,
    ]
    return "\n".join(lines)
