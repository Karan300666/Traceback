"""Print similarity scores for related and unrelated sample pairs, next to the current
thresholds, so they can be re-tuned for the embedding model. Uses only made-up samples.

Usage (from backend/):  uv run python scripts/similarity_check.py
Costs a fraction of a cent (text-embedding-3-small).
"""

import asyncio
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from app.core.config import get_settings
from app.services.embeddings import EMBEDDING_MODEL, embed_document, embed_query

# (setting, how it is compared, [(label, left, right, should_pass)])
# left is embedded as a query for "query" checks, as a document for "document" checks.
CHECKS: list[tuple[str, str, list[tuple[str, str, str, bool]]]] = [
    ("evidence_min_similarity (question -> email; also within evidence_relative_margin of the best)", "query", [
        ("related", "When is the Project X launch deadline?",
         "Project X launch moved\nAfter the QA review we moved the Project X launch to Friday, March 14.", True),
        ("related", "How much was the Acme invoice?",
         "Invoice #4821 from Acme Corp\nTotal $8,450.00 for October consulting, due December 1.", True),
        ("related", "What did Priya say about the hiring plan?",
         "Re: Q1 hiring plan\nHold the two backend roles until February and open the designer role now. - Priya", True),
        ("unrelated", "When is the Project X launch deadline?",
         "Your weekly digest\nTop stories: 10 productivity tips and a new podcast episode.", False),
        ("unrelated", "How much was the Acme invoice?",
         "Your password was changed\nIf you did not make this change, contact support.", False),
    ]),
    ("memory_min_similarity (question -> stored memory)", "query", [
        ("related", "Summarize my project's status", "The user works on Project X, the billing migration.", True),
        ("related", "What should I focus on this week?", "The user is a backend engineer on the payments team.", True),
        ("related", "Draft a short update for my manager", "The user prefers short bullet-point answers.", True),
        ("unrelated", "What is the capital of France?", "The user works on Project X, the billing migration.", False),
        ("unrelated", "Explain what a webhook is", "The user prefers short bullet-point answers.", False),
    ]),
    ("memory_candidate_similarity (new fact -> existing fact, checked for contradiction)", "document", [
        ("same topic", "The user now works on Project Y.", "The user works on Project X, the billing migration.", True),
        ("same topic", "The user prefers detailed answers.", "The user prefers short bullet-point answers.", True),
        ("other topic", "The user prefers detailed answers.", "The user works on Project X, the billing migration.", False),
    ]),
    ("memory_duplicate_similarity (new fact -> existing fact, skipped as a duplicate)", "document", [
        ("duplicate", "The user works on the payments team.", "The user is on the payments team.", True),
        ("duplicate", "The user prefers short answers.", "The user likes short answers.", True),
        ("different", "The user now works on Project Y.", "The user works on Project X, the billing migration.", False),
    ]),
]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


async def main() -> None:
    settings = get_settings()
    print(f"Embedding model: {EMBEDDING_MODEL}\n")
    for title, mode, pairs in CHECKS:
        setting = title.split()[0]
        threshold = float(getattr(settings, setting))
        print(f"{title}\n  current {setting} = {threshold}")
        passing: list[float] = []
        failing: list[float] = []
        for label, left, right, should_pass in pairs:
            left_vec = await (embed_query(left) if mode == "query" else embed_document(left))
            score = cosine(left_vec, await embed_document(right))
            (passing if should_pass else failing).append(score)
            verdict = "passes" if score >= threshold else "below"
            wrong = " <- WRONG SIDE" if (score >= threshold) != should_pass else ""
            print(f"  {score:.3f}  {verdict:6} {label:11} {left[:45]!r} -> {right[:45]!r}{wrong}")
        low, high = min(passing), max(failing)
        hint = f"between {high:.2f} and {low:.2f}" if low > high else "no clean split in these samples"
        print(f"  lowest should-pass {low:.3f}, highest should-not-pass {high:.3f}: pick a value {hint}\n")
    print("Set the chosen values in backend/.env, e.g. MEMORY_MIN_SIMILARITY=0.35, then restart.")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
