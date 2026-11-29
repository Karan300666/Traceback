"""Notion search: title searches, the page cap, and reading the pages concurrently."""

import asyncio
import json

import httpx

from app.agent.plan import SearchStep, Source, TimeRange
from app.tools import notion


def _step(keywords: list[str]) -> SearchStep:
    return SearchStep(source=Source.NOTION, keywords=keywords, status=None, person=None, time_range=TimeRange.ANY)


def _page(page_id: str, edited: str) -> dict[str, object]:
    return {
        "object": "page", "id": page_id, "url": f"https://www.notion.so/{page_id}", "last_edited_time": edited,
        "properties": {"title": {"type": "title", "title": [{"plain_text": f"Page {page_id}"}]}},
    }


class FakeNotion:
    def __init__(self, results: dict[str, list[dict[str, object]]]) -> None:
        self.results = results
        self.reads: list[str] = []
        self.in_flight = self.max_in_flight = 0
        self.transport = httpx.MockTransport(self.handle)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            query = json.loads(request.content)["query"]
            return httpx.Response(200, json={"results": self.results.get(query, [])})
        page_id = request.url.path.split("/")[-2]
        self.reads.append(page_id)
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        await asyncio.sleep(0.01)
        self.in_flight -= 1
        return httpx.Response(200, json={"markdown": f"content of {page_id}"})


async def test_at_most_three_pages_are_read_all_at_once() -> None:
    pages = [_page(f"p{i}", f"2026-11-{10 + i}T00:00:00.000Z") for i in range(6)]
    # p0 matches both searches, so it ranks first; the rest by last edit, newest first.
    fake = FakeNotion({"roadmap": pages, "plan": [pages[0]]})

    found = await notion.search_notion(_step(["roadmap", "plan"]), "tok", transport=fake.transport)

    assert notion.MAX_PAGES == 3
    assert [e.ref for e in found] == ["notion:p0", "notion:p5", "notion:p4"]
    assert sorted(fake.reads) == ["p0", "p4", "p5"]
    assert fake.max_in_flight == 3  # read concurrently
    assert found[0].snippet == "content of p0"
