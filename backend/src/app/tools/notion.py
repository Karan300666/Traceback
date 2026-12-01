"""Notion search.

Notion's search API matches page titles only. Each keyword is searched as a title; when that
finds fewer than MAX_PAGES pages, the keywords' single words are searched too ("launch date"
finds "Launch plan"). Pages are ranked by how many searches found them, a search that finds
few pages counting more (a word in every title, like the project's name, says little), then
by last edit. The best MAX_PAGES pages are read in full.

When that order cannot tell the pages apart (a tie at the cut-off: "Kestrel" is in every title
and "staging" in none), the tied pages are ordered by how close their titles are to the
question (the router's vector, so only the titles are embedded) and up to MAX_PAGES_VAGUE are
read. When no title matches at all, the most recently edited pages are listed (an empty query)
and chosen the same way, by title.
"""

import asyncio
import math
import re
from datetime import datetime
from typing import Any

import httpx
import structlog

from app.agent.evidence import Evidence
from app.agent.plan import SearchStep, Source
from app.services.embeddings import embed_many

log = structlog.get_logger()

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2026-03-11"
MAX_QUERIES = 3
MAX_WORD_QUERIES = 4  # single-word searches when the keywords find too few pages
PAGE_SIZE = 10
MAX_PAGES = 3  # pages read in full per search; ranking keeps the relevant ones
MAX_PAGES_VAGUE = 5  # when the title searches cannot tell the pages apart
BROWSE_PAGE_SIZE = 50  # pages listed when no title matches
MAX_SNIPPET_CHARS = 1500
CONCURRENCY = MAX_PAGES  # every page is read at the same time
TIMEOUT = 15.0


# Words too common to find a page by its title.
_STOPWORDS = {
    "a", "an", "and", "are", "about", "for", "from", "how", "in", "into", "is", "of", "on", "or",
    "our", "the", "this", "that", "to", "what", "when", "where", "which", "who", "why", "with",
}
_WORD = re.compile(r"[^\W_]+(?:[-'][^\W_]+)*")


def build_queries(step: SearchStep) -> list[str]:
    queries: list[str] = []
    for word in step.keywords:
        cleaned = word.strip()
        if cleaned and cleaned.lower() not in {q.lower() for q in queries}:
            queries.append(cleaned)
    return queries[:MAX_QUERIES]


def word_queries(queries: list[str]) -> list[str]:
    """The single words of multi-word queries, not already searched, at most MAX_WORD_QUERIES."""
    searched = {q.lower() for q in queries}
    words: list[str] = []
    for query in queries:
        found = _WORD.findall(query)
        if len(found) < 2:
            continue
        for word in found:
            lowered = word.lower()
            if len(word) > 1 and lowered not in _STOPWORDS and lowered not in searched:
                searched.add(lowered)
                words.append(word)
    return words[:MAX_WORD_QUERIES]


async def _search_titles(client: httpx.AsyncClient, query: str, page_size: int = PAGE_SIZE) -> list[dict[str, Any]]:
    """Pages whose title matches the query; an empty query lists all pages, newest first."""
    response = await client.post(
        f"{NOTION_API}/search",
        json={
            "query": query,
            "filter": {"property": "object", "value": "page"},
            "sort": {"timestamp": "last_edited_time", "direction": "descending"},
            "page_size": page_size,
        },
    )
    response.raise_for_status()
    results: list[dict[str, Any]] = response.json()["results"]
    return results


def _usable(page: dict[str, Any]) -> bool:
    return page.get("object") == "page" and not page.get("in_trash") and "url" in page


def _scored_pages(result_lists: list[list[dict[str, Any]]]) -> list[tuple[dict[str, Any], float]]:
    """Each search that found a page adds 1 / (pages that search found); best first, then newest."""
    pages: dict[str, dict[str, Any]] = {}
    score: dict[str, float] = {}
    for results in result_lists:
        usable = [page for page in results if _usable(page)]
        for page in usable:
            pages[page["id"]] = page
            score[page["id"]] = score.get(page["id"], 0.0) + 1 / len(usable)
    ordered = sorted(
        pages.values(),
        key=lambda p: (round(score[p["id"]], 6), p.get("last_edited_time", "")),
        reverse=True,
    )
    return [(p, round(score[p["id"]], 6)) for p in ordered]


def _rank_pages(result_lists: list[list[dict[str, Any]]], limit: int = MAX_PAGES) -> list[dict[str, Any]]:
    return [page for page, _ in _scored_pages(result_lists)[:limit]]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


async def _choose_pages(
    scored: list[tuple[dict[str, Any], float]], query_vector: list[float] | None
) -> list[dict[str, Any]]:
    """The pages to read: the best MAX_PAGES, or, when pages are tied at the cut-off and the
    question's vector is known, the clear winners plus the tied pages closest to the question
    by title, up to MAX_PAGES_VAGUE in all."""
    if len(scored) <= MAX_PAGES or query_vector is None or scored[MAX_PAGES - 1][1] != scored[MAX_PAGES][1]:
        return [page for page, _ in scored[:MAX_PAGES]]
    cutoff = scored[MAX_PAGES - 1][1]
    ahead = [page for page, score in scored if score > cutoff]
    tied = [page for page, score in scored if score == cutoff]
    try:
        vectors = await embed_many([_page_title(page) for page in tied], kind="notion_titles")
    except Exception:  # noqa: BLE001 - any embedding failure: fall back to the plain order
        log.warning("notion_title_ranking_failed")
        return [page for page, _ in scored[:MAX_PAGES]]
    closeness = {page["id"]: _cosine(query_vector, v) for page, v in zip(tied, vectors, strict=True)}
    tied.sort(key=lambda p: closeness[p["id"]], reverse=True)
    return (ahead + tied)[: max(MAX_PAGES_VAGUE, len(ahead))]


async def _page_markdown(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, page_id: str
) -> str | None:
    async with sem:
        try:
            response = await client.get(f"{NOTION_API}/pages/{page_id}/markdown")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            log.warning("notion_markdown_failed", page_id=page_id, error=type(exc).__name__)
            return None
    markdown = response.json().get("markdown")
    return markdown if isinstance(markdown, str) else None


def _page_title(page: dict[str, Any]) -> str:
    for prop in page.get("properties", {}).values():
        if prop.get("type") == "title":
            text = "".join(part.get("plain_text", "") for part in prop.get("title", []))
            if text.strip():
                return text.strip()
    return "(untitled)"


def _to_evidence(page: dict[str, Any], markdown: str | None) -> Evidence:
    snippet = (
        markdown.strip()[:MAX_SNIPPET_CHARS]
        if markdown and markdown.strip()
        else "(Page content could not be loaded or is empty; only the title matched.)"
    )
    edited = page.get("last_edited_time")
    return Evidence(
        ref=f"notion:{page['id']}",
        source=Source.NOTION,
        title=_page_title(page),
        snippet=snippet,
        url=page["url"],
        author=None,
        timestamp=datetime.fromisoformat(edited) if edited else None,
    )


async def search_notion(
    step: SearchStep,
    token: str,
    transport: httpx.AsyncBaseTransport | None = None,
    query_vector: list[float] | None = None,
) -> list[Evidence]:
    """Title searches run concurrently; the best MAX_PAGES pages are then read all at once."""
    queries = build_queries(step)
    if not queries:
        return []

    headers = {"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION}
    async with httpx.AsyncClient(headers=headers, timeout=TIMEOUT, transport=transport) as client:
        result_lists = list(await asyncio.gather(*(_search_titles(client, q) for q in queries)))
        words = word_queries(queries) if len(_rank_pages(result_lists)) < MAX_PAGES else []
        if words:
            result_lists += await asyncio.gather(*(_search_titles(client, w) for w in words))
        browsed = not _scored_pages(result_lists) and query_vector is not None
        if browsed:
            result_lists = [await _search_titles(client, "", BROWSE_PAGE_SIZE)]
        pages = await _choose_pages(_scored_pages(result_lists), query_vector)
        sem = asyncio.Semaphore(CONCURRENCY)
        contents = await asyncio.gather(
            *(_page_markdown(client, sem, page["id"]) for page in pages)
        )
    # Counts only: the terms come from the question.
    log.info("notion_search", queries=len(queries), word_queries=len(words), browsed=browsed, results=len(pages))
    return [_to_evidence(page, md) for page, md in zip(pages, contents, strict=True)]