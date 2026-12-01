import math
import re
import uuid
from collections.abc import Collection, Sequence
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog

from app.agent.evidence import Evidence
from app.agent.plan import SearchStep, Source
from app.agent.state import AgentState
from app.core.config import get_settings
from app.db.models import Provider
from app.db.session import SingleStatementSession
from app.memory.recall import recall_memories
from app.services import search_cache
from app.services.connections import (
    NeedsReconnect,
    NeedsSiteChoice,
    NotConnected,
    TokenRefreshFailed,
    get_valid_access_token,
    jira_site_and_token,
    refresh_after_unauthorized,
)
from app.services.embeddings import embed_many
from app.tools import fixtures
from app.tools.gmail import search_gmail
from app.tools.jira import issue_keys, search_jira
from app.tools.notion import search_notion

log = structlog.get_logger()

MAX_EVIDENCE = 8


async def recall_texts(user_id: str, query: str, query_vector: list[float] | None = None) -> list[str]:
    """The user's memories relevant to `query`, formatted for the answer prompt. Raises on error."""
    async with SingleStatementSession() as session:  # one read: one round trip
        recalled = await recall_memories(session, uuid.UUID(user_id), query, query_vector=query_vector)
    log.info(
        "memory_recalled",
        count=len(recalled),
        scores=[round(r.similarity, 3) for r in recalled],
        reused_vector=query_vector is not None,
    )
    return [f"[{r.type.value}] {r.text}" for r in recalled]


async def memory_search(payload: dict[str, Any]) -> dict[str, Any]:
    query = payload.get("memory_query")
    user_id = payload.get("user_id")
    if not query or not user_id:
        return {"memories": []}
    try:
        memories = await recall_texts(user_id, query, payload.get("query_vector"))
    except Exception:
        log.exception("memory_search_failed")
        return {"memories": [], "errors": ["long-term memory could not be searched"]}
    return {"memories": memories}


async def fetch_source(payload: dict[str, Any]) -> dict[str, Any]:
    step: SearchStep = payload["step"]
    name = step.source.value
    if fixtures.enabled():
        # Evaluation only: the fake workspace, never the user's tokens or the search cache.
        try:
            return {"evidence": await fixtures.search(step, payload.get("question_vector"))}
        except Exception as exc:
            log.exception("fixture_search_failed", source=name)
            return {"errors": [f"{name} could not be searched ({type(exc).__name__})"]}
    cached = await search_cache.get(payload["user_id"], step)
    if cached is not None:
        log.info("search_cache_hit", source=name, results=len(cached))
        return {"evidence": cached}
    try:
        if step.source == Source.GMAIL:
            user_id = uuid.UUID(payload["user_id"])
            token = await get_valid_access_token(user_id, Provider.GMAIL)
            try:
                items = await search_gmail(step, token)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 401:
                    raise
                # Google rejected the token (revoked, or expired early): refresh once and retry.
                token = await refresh_after_unauthorized(user_id, Provider.GMAIL, token)
                items = await search_gmail(step, token)
        elif step.source == Source.NOTION:
            user_id = uuid.UUID(payload["user_id"])
            token = await get_valid_access_token(user_id, Provider.NOTION)
            try:
                items = await search_notion(step, token, query_vector=payload.get("question_vector"))
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 401:
                    raise
                # Notion rejected the token: refresh once and retry.
                token = await refresh_after_unauthorized(user_id, Provider.NOTION, token)
                items = await search_notion(step, token, query_vector=payload.get("question_vector"))
        elif step.source == Source.JIRA:
            user_id = uuid.UUID(payload["user_id"])
            site, token = await jira_site_and_token(user_id)
            try:
                items = await search_jira(step, token, site)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 401:
                    raise
                # A refresh invalidates the previous access token (rotating tokens): if another
                # request refreshed first, this reuses its token instead of refreshing again.
                token = await refresh_after_unauthorized(user_id, Provider.JIRA, token)
                items = await search_jira(step, token, site)
        else:
            return {"errors": [f"{name} search is not built yet"]}
        await search_cache.put(payload["user_id"], step, items)
        return {"evidence": items}
    except NotConnected:
        return {"errors": [f"{name} is not connected"]}
    except NeedsReconnect:
        return {"errors": [f"{name} needs to be reconnected by the user"]}
    except NeedsSiteChoice:
        return {"errors": [f"{name} is connected, but the user must choose a site in Settings > Connections"]}
    except TokenRefreshFailed:
        return {"errors": [f"{name} could not be refreshed right now"]}
    except httpx.HTTPStatusError as exc:
        log.warning("fetch_http_error", source=name, status=exc.response.status_code)
        return {"errors": [f"{name} returned HTTP {exc.response.status_code}"]}
    except Exception as exc:
        log.exception("fetch_failed", source=name)
        return {"errors": [f"{name} could not be searched ({type(exc).__name__})"]}


async def merge_evidence(state: AgentState) -> dict[str, Any]:
    seen: set[str] = set()
    merged = []
    for item in state.get("evidence", []):
        if item.ref not in seen:
            seen.add(item.ref)
            merged.append(item)
    return {"merged": merged}


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _newest_first(items: list[Evidence]) -> list[Evidence]:
    oldest = datetime.min.replace(tzinfo=UTC)
    return sorted(items, key=lambda e: e.timestamp or oldest, reverse=True)


def _assign_cite_ids(items: list[Evidence]) -> list[Evidence]:
    counters: dict[str, int] = {}
    ranked = []
    for item in items:
        prefix = item.source.value.upper()
        counters[prefix] = counters.get(prefix, 0) + 1
        ranked.append(item.model_copy(update={"cite_id": f"{prefix}-{counters[prefix]}"}))
    return ranked


async def _score(
    question: str,
    items: list[Evidence],
    question_vector: list[float] | None = None,
    searches: Sequence[tuple[Source, str]] = (),
) -> list[tuple[Evidence, float, list[float]]]:
    """Similarity of each item to the question (and the item's vector), from ONE embeddings
    request for all items (plus the question, unless the router already embedded it, plus the
    search words of each step). An item scores the better of its similarity to the question and
    to the search words of its own source: a follow-up ("are there tickets for them?") names its
    topic only in the planner's keywords."""
    texts = [f"{item.title}\n{item.snippet}" for item in items]
    queries = [text for _, text in searches]
    head = [question] if question_vector is None else []
    vectors = await embed_many([*head, *queries, *texts], kind="ranking")
    if question_vector is None:
        question_vector, vectors = vectors[0], vectors[1:]
    query_vectors, item_vectors = vectors[: len(queries)], vectors[len(queries):]
    scored = []
    for item, vector in zip(items, item_vectors, strict=True):
        score = _cosine(question_vector, vector)
        for (source, _), query_vector in zip(searches, query_vectors, strict=True):
            if source == item.source:
                score = max(score, _cosine(query_vector, vector))
        scored.append((item, score, vector))
    return scored


def _steps(state: AgentState) -> list[SearchStep]:
    plan = state.get("plan")
    return list(plan.steps) if plan else []


def _search_texts(steps: list[SearchStep]) -> list[tuple[Source, str]]:
    """Each step's keywords as one text, once per source and text."""
    texts: list[tuple[Source, str]] = []
    for step in steps:
        text = " ".join(k.strip() for k in step.keywords if k.strip())
        if text and (step.source, text) not in texts:
            texts.append((step.source, text))
    return texts


_WORD = re.compile(r"[^\W_]+")
_COMMON = {"a", "an", "and", "the", "of", "for", "in", "on", "to", "or", "is", "are", "with"}


def _all_words(step: SearchStep) -> list[str]:
    return [w for k in step.keywords for w in _WORD.findall(k.lower()) if w not in _COMMON]


def _has_every_word(item: Evidence, words: list[str]) -> bool:
    """Every search word starts a word of the item ("blocker" matches "blockers")."""
    text = f"{item.title}\n{item.snippet}".lower()
    return all(re.search(rf"\b{re.escape(w)}", text) for w in words)


def _full_matches(items: list[Evidence], steps: list[SearchStep]) -> set[str]:
    """Items that contain every word of a search of their source with two words or more: the
    search was made for exactly them, even when their title sounds unlike the question
    ("session ID not rotated" for "any launch blockers left?")."""
    refs: set[str] = set()
    for step in steps:
        words = _all_words(step)
        if len(words) < 2:
            continue
        refs |= {item.ref for item in items if item.source == step.source and _has_every_word(item, words)}
    return refs


def _named_refs(steps: list[SearchStep]) -> set[str]:
    """Jira issues the plan asked for by key ("KST-118"): the user named them, so they are kept
    whatever their similarity (a short ticket can score low against the question)."""
    return {f"jira:{key}" for s in steps if s.source == Source.JIRA for key in issue_keys(s.keywords)}


def _keep(
    scored: list[tuple[Evidence, float, list[float]]],
    threshold: float,
    named: set[str],
    floor: float,
    source_floor: float,
    full: Collection[str] = (),
) -> list[Evidence]:
    """At most MAX_EVIDENCE items, by priority: issues named by key; items above the threshold;
    items that contain every search word (`full`); then each source's best item when it is within
    twice the margin of the best (a question with two parts, "the budget, and the approved spend",
    has a weaker match in its second source, which the relative threshold alone would drop).
    Returned in score order (`scored` is sorted best first)."""
    order = {item.ref: n for n, (item, _, _) in enumerate(scored)}
    picked: list[Evidence] = []

    def take(item: Evidence) -> None:
        if len(picked) < MAX_EVIDENCE and item not in picked:
            picked.append(item)

    for item, score, _ in scored:
        if item.ref in named:
            take(item)
    for item, score, _ in scored:
        if score >= threshold:
            take(item)
    for item, score, _ in scored:
        if item.ref in full and score >= floor / 2:  # a full match still has to be about something
            take(item)
    sources = {item.source for item in picked}
    for item, score, _ in scored:
        if item.source not in sources and score >= max(floor, source_floor):
            take(item)
            sources.add(item.source)
    return sorted(picked, key=lambda i: order[i.ref])


async def rank_results(state: AgentState) -> dict[str, Any]:
    merged = state.get("merged", [])
    if not merged:
        return {"ranked": []}
    vectors: dict[str, list[float]] = {}
    steps = _steps(state)
    try:
        scored = await _score(state["question"], merged, state.get("question_vector"), _search_texts(steps))
    except Exception:
        log.exception("ranking_failed_fallback")
        top = _newest_first(merged)[:MAX_EVIDENCE]
    else:
        scored.sort(key=lambda row: row[1], reverse=True)
        settings = get_settings()
        best = scored[0][1]
        # Relative to the best match: an absolute bar alone drops the right email when every
        # score is moderate, which is normal for this embedding model.
        threshold = max(settings.evidence_min_similarity, best - settings.evidence_relative_margin)
        top = _keep(scored, threshold, _named_refs(steps), settings.evidence_min_similarity,
                    best - 2 * settings.evidence_relative_margin, _full_matches(merged, steps))
        vectors = {item.ref: vector for item, _, vector in scored}
        log.info(
            "evidence_ranked",
            scores=[round(score, 3) for _, score, _ in scored],
            threshold=round(threshold, 3),
            kept=len(top),
        )
    ranked = _assign_cite_ids(top)
    # Kept for the follow-up citation check, so the evidence is not embedded again.
    evidence_vectors = {e.cite_id: vectors[e.ref] for e in ranked if e.cite_id and e.ref in vectors}
    return {"ranked": ranked, "evidence_vectors": evidence_vectors}
   