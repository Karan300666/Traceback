"""Tune the embedding thresholds of the follow-up citation check (agent/citations.py).

Prints the similarity between answer sentences and the evidence they cite (title + text, as
ranking embeds it), for sentences the evidence supports, sentences citing unrelated evidence,
and sentences with a wrong detail. Only made-up samples.

- CITATION_SUPPORT_HIGH: at or above it (and with every number/date found in the evidence) a
  cited sentence counts as supported without asking the LLM judge. Must sit above every
  unsupported pair.
- CITATION_SUPPORT_LOW: below it the citation is weak without asking the judge. Must sit below
  every supported pair, including real ones: real answers had supported sentences as low as
  0.26 (longer, noisier evidence than these samples), so it is 0 (off) by default.
- In between, the judge decides. Wrong details score like supported ones: that is what the
  number/date check and the judge are for.

Usage (from backend/):  uv run python scripts/citation_support_check.py
Costs a fraction of a cent (text-embedding-3-small).
"""

import asyncio
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from app.agent.citations import details_found, strip_citations
from app.core.config import get_settings
from app.services.embeddings import embed_many

LAUNCH = ("Project X launch moved", ("Hi all, after the QA review on Tuesday we agreed to move the Project X launch "
          "to Friday, March 14. Marketing goes live the same day and the press release goes out the Monday "
          "after. Please update your calendars and let me know about any conflicts. Thanks, Sam"))
INVOICE = ("Invoice #4821 from Acme Corp", ("Hello, please find attached invoice #4821 for October consulting "
           "services. Total due: $8,450.00, payable within 30 days (by December 1). Bank details are in the "
           "PDF. Regards, Acme Corp billing"))
TICKET = ("PAY-212 Checkout fails for saved cards", ("Status: In Progress. Assignee: Priya Natarajan. Customers "
          "with a saved card see a 500 error at checkout since the 3.2 release. Root cause looks like the "
          "token refresh in the payments client. Updated 2 days ago."))
HIRING = ("Q1 hiring plan", ("Decisions from the leadership sync: hold the two backend roles until February; "
          "open the product designer role now; Lee owns interview scheduling. Budget review on Jan 20."))
DIGEST = ("Your weekly digest", ("Top stories this week: 10 productivity tips, a new podcast episode about remote "
          "work, and an invitation to our community meetup."))

# (kind, sentence, (title, text)); kind: supported | unrelated | wrong_detail
PAIRS: list[tuple[str, str, tuple[str, str]]] = [
    ("supported", "The Project X launch moved to Friday, March 14 [GMAIL-1].", LAUNCH),
    ("supported", "Marketing goes live on the same day as the launch [GMAIL-1].", LAUNCH),
    ("supported", "Acme's invoice #4821 is for $8,450.00 [GMAIL-2].", INVOICE),
    ("supported", "The invoice is due within 30 days [GMAIL-2].", INVOICE),
    ("supported", "PAY-212 is in progress and assigned to Priya Natarajan [JIRA-1].", TICKET),
    ("supported", "Checkout has failed for customers with saved cards since the 3.2 release [JIRA-1].", TICKET),
    ("supported", "The two backend roles are on hold until February [NOTION-1].", HIRING),
    ("supported", "Lee owns interview scheduling [NOTION-1].", HIRING),
    ("unrelated", "The Project X launch moved to Friday, March 14 [GMAIL-3].", DIGEST),
    ("unrelated", "Acme's invoice #4821 is for $8,450.00 [JIRA-1].", TICKET),
    ("unrelated", "PAY-212 is assigned to Priya [NOTION-1].", HIRING),
    ("unrelated", "Lee owns interview scheduling [GMAIL-1].", LAUNCH),
    ("unrelated", "The budget review is on January 20 [GMAIL-2].", INVOICE),
    ("wrong_detail", "The Project X launch moved to Monday, March 17 [GMAIL-1].", LAUNCH),
    ("wrong_detail", "Acme's invoice is for $4,850.00 [GMAIL-2].", INVOICE),
    ("wrong_detail", "PAY-212 is done [JIRA-1].", TICKET),
    ("wrong_detail", "The designer role is on hold until February [NOTION-1].", HIRING),
]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


async def main() -> None:
    sentences = [strip_citations(s) for _, s, _ in PAIRS]
    evidence = [f"{title}\n{text}" for _, _, (title, text) in PAIRS]
    vectors = await embed_many(sentences + evidence)
    s_vecs, e_vecs = vectors[: len(PAIRS)], vectors[len(PAIRS):]
    settings = get_settings()
    print(f"current: high={settings.citation_support_high} low={settings.citation_support_low}\n")
    by_kind: dict[str, list[float]] = {}
    for (kind, sentence, (title, text)), sv, ev in zip(PAIRS, s_vecs, e_vecs, strict=True):
        score = cosine(sv, ev)
        by_kind.setdefault(kind, []).append(score)
        details = "ok" if details_found(sentence, [f"{title} {text}"]) else "MISSING"
        print(f"{kind:<13} {score:.3f}  details {details:<8} {sentence}")
    print()
    for kind, scores in by_kind.items():
        print(f"{kind:<13} min {min(scores):.3f}  max {max(scores):.3f}")


if __name__ == "__main__":
    asyncio.run(main())
