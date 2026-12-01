"""Notion search: title searches, the page cap, and reading the pages concurrently."""

import asyncio
import json

import httpx
import pytest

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


def test_word_queries_split_multi_word_keywords() -> None:
    assert notion.word_queries(["launch date", "on-call", "Q4 budget for the team"]) == [
        "launch", "date", "Q4", "budget"]  # single-word keywords are already searched; max 4
    assert notion.word_queries(["roadmap", "Roadmap plan"]) == ["plan"]


async def test_single_words_are_searched_when_the_keywords_find_too_few_pages() -> None:
    plan = _page("plan", "2026-11-01T00:00:00.000Z")
    fake = FakeNotion({"launch": [plan]})
    found = await notion.search_notion(_step(["launch date"]), "tok", transport=fake.transport)
    assert [e.ref for e in found] == ["notion:plan"]


async def test_no_word_searches_when_the_keywords_find_enough() -> None:
    pages = [_page(f"p{i}", f"2026-11-{10 + i}T00:00:00.000Z") for i in range(3)]
    fake = FakeNotion({"launch date": pages, "launch": [_page("other", "2026-11-30T00:00:00.000Z")]})
    found = await notion.search_notion(_step(["launch date"]), "tok", transport=fake.transport)
    assert {e.ref for e in found} == {"notion:p0", "notion:p1", "notion:p2"}


async def test_a_word_in_every_title_counts_less_than_a_rare_one() -> None:
    project = [_page(f"p{i}", f"2026-11-{20 + i}T00:00:00.000Z") for i in range(5)]  # newest: p4
    onboarding = _page("p0", "2026-11-20T00:00:00.000Z")
    fake = FakeNotion({"Kestrel": project, "onboarding": [onboarding]})
    found = await notion.search_notion(_step(["Kestrel", "onboarding"]), "tok", transport=fake.transport)
    assert found[0].ref == "notion:p0"  # found by both, and "onboarding" is rare


async def test_tied_pages_are_chosen_by_title_closeness_and_more_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    # "Kestrel" is in every title and "staging" in none: the search cannot tell the pages apart.
    titles = {f"p{i}": f"Kestrel page {i}" for i in range(7)}
    titles["p0"] = "Kestrel engineering onboarding"  # the oldest page, but the closest title
    pages = [_page(pid, f"2026-11-{10 + i}T00:00:00.000Z") for i, pid in enumerate(titles)]
    for page in pages:
        page["properties"] = {"title": {"type": "title", "title": [{"plain_text": titles[str(page["id"])]}]}}
    fake = FakeNotion({"Kestrel": pages})

    async def fake_embed(texts: list[str], kind: str = "document") -> list[list[float]]:
        return [[1.0, 0.0] if "onboarding" in t else [0.0, 1.0] for t in texts]

    monkeypatch.setattr(notion, "embed_many", fake_embed)
    found = await notion.search_notion(_step(["Kestrel", "staging"]), "tok", transport=fake.transport,
                                       query_vector=[1.0, 0.0])
    assert found[0].ref == "notion:p0"
    assert len(found) == notion.MAX_PAGES_VAGUE
    # Without the question's vector: the newest MAX_PAGES, as before.
    found = await notion.search_notion(_step(["Kestrel", "staging"]), "tok", transport=fake.transport)
    assert [e.ref for e in found] == ["notion:p6", "notion:p5", "notion:p4"]


async def test_when_no_title_matches_the_closest_titles_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    contacts = _page("contacts", "2026-11-01T00:00:00.000Z")
    contacts["properties"] = {"title": {"type": "title", "title": [{"plain_text": "Vendor contacts"}]}}
    others = [_page(f"p{i}", f"2026-11-{10 + i}T00:00:00.000Z") for i in range(6)]
    fake = FakeNotion({"": [*others, contacts]})  # only the empty query (a listing) finds pages

    async def fake_embed(texts: list[str], kind: str = "document") -> list[list[float]]:
        return [[1.0, 0.0] if "contacts" in t else [0.0, 1.0] for t in texts]

    monkeypatch.setattr(notion, "embed_many", fake_embed)
    found = await notion.search_notion(_step(["account manager"]), "tok", transport=fake.transport,
                                       query_vector=[1.0, 0.0])
    assert found[0].ref == "notion:contacts"
    # Without the question's vector there is nothing to choose by: no listing, no pages.
    assert await notion.search_notion(_step(["account manager"]), "tok", transport=fake.transport) == []
