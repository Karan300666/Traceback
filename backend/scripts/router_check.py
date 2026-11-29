"""Check the semantic router's thresholds on held-out questions (not in router_examples.toml).

Prints, for a grid of ROUTER_MIN_SIMILARITY x ROUTER_MIN_MARGIN, how many questions skip the
planner and how many of those are routed wrongly. The costly mistake is a question that needs
search or memory being answered as general or small talk (it gets no data), so those are
counted separately as "harmful". Wrong in the other direction only costs a planner call.

--bench also routes the questions in bench/questions.toml (git-ignored) and prints counts only,
never the questions: small_talk and general should skip the planner, tool_search never should.

Usage (from backend/):  uv run python scripts/router_check.py [--bench] [--show]
Costs a fraction of a cent (text-embedding-3-small).
"""

import argparse
import asyncio
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from app.agent.router import RouteLabel, decide, example_index, route_scores
from app.core.config import get_settings
from app.services.embeddings import embed_many

S, G, SEARCH, MEM = RouteLabel.SMALL_TALK, RouteLabel.GENERAL, RouteLabel.NEEDS_SEARCH, RouteLabel.NEEDS_MEMORY

HELD_OUT: list[tuple[RouteLabel, str]] = [
    (S, "heyy what's up"), (S, "you are so helpful, love it"), (S, "good evening, hope all is well"),
    (S, "haha that's funny"), (S, "brb"), (S, "nice, appreciate the help today"),
    (S, "how's life treating you?"), (S, "never mind, all sorted"),
    (G, "What's the difference between a list and a tuple in Python?"),
    (G, "How do I ask my boss for a raise?"), (G, "Explain OAuth in simple terms."),
    (G, "What are best practices for code review?"), (G, "Draft a short thank-you note to a mentor."),
    (G, "What does ROI stand for and how is it calculated?"), (G, "How long should a slide presentation be?"),
    (G, "Which sources can you search?"), (G, "What is a Gantt chart?"),
    (G, "How do I write a good bug report?"), (G, "Convert 50 kilometers to miles."),
    (G, "What's the best way to run a brainstorming session?"),
    (SEARCH, "What's the status of the launch?"), (SEARCH, "How is the migration project going?"),
    (SEARCH, "Can you draft a reply to Sam's last email?"), (SEARCH, "Who is working on the payments ticket?"),
    (SEARCH, "Any updates from the vendor?"), (SEARCH, "What was discussed in the last all-hands?"),
    (SEARCH, "Which pull requests or tickets mention the outage?"), (SEARCH, "What's due before Friday?"),
    (SEARCH, "Did legal approve the NDA?"), (SEARCH, "Summarize my unread emails."),
    (SEARCH, "What's in the Q4 planning doc?"), (SEARCH, "What did we agree with Acme on pricing?"),
    (SEARCH, "What is the budget for the marketing campaign?"), (SEARCH, "Who is Alex?"),
    # Look general, but the answer is the company's own (a Notion page, a ticket, an email):
    (SEARCH, "How do I request vacation days?"), (SEARCH, "How do I get access to the staging server?"),
    (SEARCH, "What's the plan for next sprint?"), (SEARCH, "What are our team's OKRs?"),
    (SEARCH, "What is our refund policy?"), (SEARCH, "How do we deploy to production?"),
    (SEARCH, "What's the wifi password for the office?"), (SEARCH, "Is the office closed on Monday?"),
    (MEM, "What company do I work for?"), (MEM, "Do you know my role?"),
    (MEM, "What's my preferred meeting length?"), (MEM, "Which projects have I mentioned to you?"),
    (MEM, "What did I say my team is called?"), (MEM, "Remind me of my working hours."),
]

SIMILARITIES = [0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]
MARGINS = [0.03, 0.05, 0.08, 0.10, 0.12, 0.15]


def harmful(truth: RouteLabel, routed: RouteLabel) -> bool:
    """Needed data but would be answered without it."""
    return truth in (SEARCH, MEM) and routed in (S, G) or truth == SEARCH and routed == MEM


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", action="store_true", help="also route bench/questions.toml (counts only)")
    parser.add_argument("--show", action="store_true", help="print each held-out question's scores")
    args = parser.parse_args()

    index = await example_index()
    vectors = await embed_many([q for _, q in HELD_OUT], kind="query")
    all_scores = [route_scores(v, index) for v in vectors]
    settings = get_settings()

    if args.show:
        for (truth, question), scores in zip(HELD_OUT, all_scores, strict=True):
            d = decide(scores, settings.router_min_similarity, settings.router_min_margin)
            mark = "HARMFUL" if d.accepted and harmful(truth, d.label) else ("ok" if d.label == truth else "wrong")
            print(f"{truth.value:<13}-> {d.label.value:<13} {d.score:.3f} +{d.margin:.3f} "
                  f"{'skip' if d.accepted else 'plan'} {mark:<8} {question}")
        print()

    print(f"examples v{index.version}: {len(index.labels)}; held-out questions: {len(HELD_OUT)}; "
          f"current: min_similarity={settings.router_min_similarity}, min_margin={settings.router_min_margin}")
    print("skips = would skip the planner (needs_search never does); wrong / harmful among accepted\n")
    print(f"{'min_sim':>8}{'margin':>8}{'accepted':>10}{'correct':>9}{'wrong':>7}{'harmful':>9}{'skips':>7}")
    for min_sim in SIMILARITIES:
        for margin in MARGINS:
            accepted = correct = wrong = bad = skips = 0
            for (truth, _), scores in zip(HELD_OUT, all_scores, strict=True):
                d = decide(scores, min_sim, margin)
                if not d.accepted:
                    continue
                accepted += 1
                correct += d.label == truth
                wrong += d.label != truth
                bad += harmful(truth, d.label)
                skips += d.label != SEARCH
            print(f"{min_sim:>8.2f}{margin:>8.2f}{accepted:>10}{correct:>9}{wrong:>7}{bad:>9}{skips:>7}")

    if args.bench:
        path = Path(__file__).resolve().parent.parent / "bench" / "questions.toml"
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        print("\nbench/questions.toml with current thresholds (counts only):")
        for kind in ("small_talk", "general", "tool_search"):
            questions = [str(q) for q in data.get(kind, [])]
            if not questions:
                continue
            counts: dict[str, int] = {}
            for v in await embed_many(questions, kind="query"):
                d = decide(route_scores(v, index), settings.router_min_similarity, settings.router_min_margin)
                key = f"{d.label.value}:{'skip' if d.accepted and d.label != SEARCH else 'planner'}"
                counts[key] = counts.get(key, 0) + 1
            print(f"  {kind:<12} {dict(sorted(counts.items()))}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
