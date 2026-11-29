import asyncio
from datetime import datetime
from typing import Any

import httpx
import structlog

from app.agent.evidence import Evidence
from app.agent.plan import SearchStep, Source

log = structlog.get_logger()

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2026-03-11"
MAX_QUERIES = 3
PAGE_SIZE = 10
MAX_PAGES = 3  # pages read in full per search; ranking keeps the relevant ones
MAX_SNIPPET_CHARS = 1500
CONCURRENCY = MAX_PAGES  # every page is read at the same time
TIMEOUT = 15.0


def build_queries(step: SearchStep) -> list[str]:
    queries: list[str] = []
    for word in step.keywords:
        cleaned = word.strip()
        if cleaned and cleaned.lower() not in {q.lower() for q in queries}:
            queries.append(cleaned)
    return queries[:MAX_QUERIES]


async def _search_titles(client: httpx.AsyncClient, query: str) -> list[dict[str, Any]]:
    response = await client.post(
        f"{NOTION_API}/search",
        json={
            "query": query,
            "filter": {"property": "object", "value": "page"},
            "sort": {"timestamp": "last_edited_time", "direction": "descending"},
            "page_size": PAGE_SIZE,
        },
    )
    response.raise_for_status()
    results: list[dict[str, Any]] = response.json()["results"]
    return results


def _rank_pages(result_lists: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    pages: dict[str, dict[str, Any]] = {}
    hits: dict[str, int] = {}
    for results in result_lists:
        for page in results:
            if page.get("object") != "page" or page.get("in_trash") or "url" not in page:
                continue
            pages[page["id"]] = page
            hits[page["id"]] = hits.get(page["id"], 0) + 1
    ordered = sorted(
        pages.values(),
        key=lambda p: (hits[p["id"]], p.get("last_edited_time", "")),
        reverse=True,
    )
    return ordered[:MAX_PAGES]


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
    step: SearchStep, token: str, transport: httpx.AsyncBaseTransport | None = None
) -> list[Evidence]:
    """Title searches run concurrently; the best MAX_PAGES pages are then read all at once."""
    queries = build_queries(step)
    if not queries:
        return []
    log.info("notion_search", queries=len(queries))  # count only: the terms come from the question

    headers = {"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION}
    async with httpx.AsyncClient(headers=headers, timeout=TIMEOUT, transport=transport) as client:
        result_lists = await asyncio.gather(*(_search_titles(client, q) for q in queries))
        pages = _rank_pages(list(result_lists))
        sem = asyncio.Semaphore(CONCURRENCY)
        contents = await asyncio.gather(
            *(_page_markdown(client, sem, page["id"]) for page in pages)
        )
    return [_to_evidence(page, md) for page, md in zip(pages, contents, strict=True)]