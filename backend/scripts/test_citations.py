import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

# Add src to sys.path so 'app' can be found
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.agent.citations import check_answer, split_sentences
from app.agent.evidence import Evidence
from app.agent.plan import Source

ranked = [
    Evidence(
        ref="gmail:1",
        source=Source.GMAIL,
        title="Deadline moved",
        snippet="The Project X launch deadline moved to Friday, March 14.",
        url="https://example.com/1",
        author="a@example.com",
        timestamp=datetime.now(UTC),
        cite_id="GMAIL-1",
    )
]

ANSWER = (
    "The Project X launch deadline moved to Friday, March 14. [GMAIL-1]\n"
    "The budget for Project X is $40,000. [GMAIL-1]\n"
    "Priya approved the new scope.\n"
    "The kickoff was on May 2. [JIRA-7]\n"
    "I could not check Notion."
)


async def main() -> None:
    result = await check_answer(split_sentences(ANSWER), ranked, [])
    print("checked:", result.checked)
    for s in result.sentences:
        print(s.verified, [i.value for i in s.issues], "|", s.text)


asyncio.run(main())