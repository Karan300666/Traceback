"""Run 10 sample questions through the answer step with both models and compare quality,
tokens and cost. Uses only made-up evidence, and the real answer prompt (build_answer_prompt).

Usage (from backend/):  uv run python scripts/compare_answer_models.py
Costs roughly $0.10-0.30 in total.
"""

import asyncio
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from app.agent.evidence import Evidence
from app.agent.nodes.answer import SYSTEM_PROMPT, build_answer_prompt
from app.agent.plan import RetrievalPlan, Route
from app.agent.state import AgentState
from app.core.config import get_settings
from app.services import llm


def mail(n: int, subject: str, body: str, sender: str = "sam@northwind.example") -> Evidence:
    return Evidence(ref=f"gmail:{n}", source="gmail", title=subject, snippet=body,  # type: ignore[arg-type]
                    url=f"https://mail.google.com/mail/u/0/#all/{n}", author=sender,
                    timestamp=datetime(2026, 11, 20 + n % 7, tzinfo=UTC), cite_id=f"GMAIL-{n}")


def page(n: int, title: str, body: str) -> Evidence:
    return Evidence(ref=f"notion:{n}", source="notion", title=title, snippet=body,  # type: ignore[arg-type]
                    url=f"https://www.notion.so/{n}", author=None,
                    timestamp=datetime(2026, 11, 18, tzinfo=UTC), cite_id=f"NOTION-{n}")


LAUNCH = mail(1, "Project X launch moved", "After the QA review we moved the Project X launch to Friday, March 14. "
              "Marketing goes live the same day; the press release is the Monday after.")
SYNC = mail(2, "Project X weekly sync", "Discussed onboarding flow and the analytics dashboard. No blockers. "
            "Lee owns the support rota from December.")
INVOICE = mail(3, "Invoice #4821 from Acme Corp", "Total $8,450.00 for October consulting. Due within 30 days, "
               "by December 1. Bank details on page 2.", "billing@acme.example")
HIRING = mail(4, "Re: Q1 hiring plan", "Hold the two backend roles until February, when budget is confirmed; "
              "open the designer role now because the redesign starts in January. - Priya", "priya@northwind.example")
GOALS = page(1, "Project X goals", "Goal 1: launch in two new markets (Spain, Brazil). Goal 2: reduce checkout "
             "drop-off by 15%. Owner: Sam. Status: on track except payments localisation (at risk).")
OFFSITE = mail(5, "Offsite location", "Booked the Lisbon venue for March 3-5. Confirm travel by Friday.",
               "priya@northwind.example")

QUESTIONS: list[tuple[str, list[Evidence]]] = [
    ("When is the Project X launch?", [LAUNCH, SYNC]),
    ("How much do we owe Acme and by when?", [INVOICE]),
    ("What did Priya decide about hiring?", [HIRING, OFFSITE]),
    ("What are the goals for Project X and is anything at risk?", [GOALS, SYNC]),
    ("Summarize everything about Project X this month.", [LAUNCH, SYNC, GOALS]),
    ("Who owns the support rota?", [SYNC]),
    ("Where is the offsite and what do I need to do?", [OFFSITE]),
    ("Did the launch date change, and why?", [LAUNCH]),
    ("What is the budget for Project Y?", [GOALS, INVOICE]),  # not in the evidence: should say so
    ("List the open decisions across my emails.", [HIRING, OFFSITE, LAUNCH]),
]


def state_for(question: str, evidence: list[Evidence]) -> AgentState:
    plan = RetrievalPlan(reasoning="sample", route=Route.EXTERNAL, memory_query=None, steps=[])
    return {"question": question, "plan": plan, "ranked": evidence, "recent_messages": [], "memories": [],
            "errors": [], "summary": None}


async def list_snapshots() -> None:
    try:
        ids = sorted([m.id async for m in llm._client().models.list() if m.id.startswith("gpt-5.4")])
        print("gpt-5.4 models available to this key:", ", ".join(ids) or "(none)")
    except Exception as exc:  # noqa: BLE001 - informational only
        print(f"Could not list models: {type(exc).__name__}")


async def main() -> None:
    settings = get_settings()
    models = [settings.openai_model_fast, settings.openai_model_answer]
    await list_snapshots()
    print(f"Reasoning effort for both: {settings.openai_reasoning_effort_answer}\n")
    totals = {m: {"cost": 0.0, "in": 0, "cached": 0, "out": 0, "reasoning": 0, "seconds": 0.0} for m in models}

    for i, (question, evidence) in enumerate(QUESTIONS, start=1):
        prompt = build_answer_prompt(state_for(question, evidence))
        print(f"=== {i}. {question}")
        for model in models:
            started = time.perf_counter()
            try:
                text, usage, served_by = await llm.generate_with_usage(prompt, SYSTEM_PROMPT, tier="answer", model=model)
            except Exception as exc:  # noqa: BLE001 - keep comparing the rest
                print(f"--- {model}: FAILED ({type(exc).__name__}: {exc})")
                continue
            seconds = time.perf_counter() - started
            cost = llm.estimate_cost(served_by, usage) or 0.0
            t = totals[model]
            t["cost"] += cost
            t["in"] += usage.input_tokens
            t["cached"] += usage.cached_input_tokens
            t["out"] += usage.output_tokens
            t["reasoning"] += usage.reasoning_tokens
            t["seconds"] += seconds
            print(f"--- {served_by}  in={usage.input_tokens} (cached {usage.cached_input_tokens}) "
                  f"out={usage.output_tokens} (reasoning {usage.reasoning_tokens})  ${cost:.5f}  {seconds:.1f}s")
            print(text, "\n")

    print("=== Totals for 10 questions")
    for model, t in totals.items():
        print(f"{model:28} ${t['cost']:.4f}  (${t['cost'] * 100:.2f} per 1,000 questions)  "
              f"in={t['in']} cached={t['cached']} out={t['out']} reasoning={t['reasoning']}  {t['seconds']:.0f}s")
    print("\nTo answer with the fast model too, set OPENAI_MODEL_ANSWER to the fast model in backend/.env.")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
