import math
import uuid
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
from app.tools.gmail import search_gmail
from app.tools.jira import search_jira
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
                items = await search_notion(step, token)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 401:
                    raise
                # Notion rejected the token: refresh once and retry.
                token = await refresh_after_unauthorized(user_id, Provider.NOTION, token)
                items = await search_notion(step, token)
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
    question: str, items: list[Evidence], question_vector: list[float] | None = None
) -> list[tuple[Evidence, float, list[float]]]:
    """Similarity of each item to the question (and the item's vector), from ONE embeddings
    request for all items (plus the question, unless the router already embedded it)."""
    texts = [f"{item.title}\n{item.snippet}" for item in items]
    if question_vector is None:
        question_vector, *item_vectors = await embed_many([question, *texts], kind="ranking")
    else:
        item_vectors = await embed_many(texts, kind="ranking")
    return [
        (item, _cosine(question_vector, vector), vector)
        for item, vector in zip(items, item_vectors, strict=True)
    ]


async def rank_results(state: AgentState) -> dict[str, Any]:
    merged = state.get("merged", [])
    if not merged:
        return {"ranked": []}
    vectors: dict[str, list[float]] = {}
    try:
        scored = await _score(state["question"], merged, state.get("question_vector"))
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
        top = [item for item, score, _ in scored if score >= threshold][:MAX_EVIDENCE]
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
   