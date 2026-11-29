"""Embeddings (OpenAI). Logfire records model, dimensions, tokens and latency, never the text."""

import time

import logfire

from app.core.turn_trace import add_embedding_tokens
from app.db.models import EMBEDDING_DIMENSIONS
from app.services.llm import _client

EMBEDDING_MODEL = "text-embedding-3-small"
# USD per 1M tokens (OpenAI pricing page, checked 2026-11-28).
EMBEDDING_PRICE_PER_MILLION = 0.02

_tokens = logfire.metric_counter("openai.embedding_tokens", unit="{token}", description="OpenAI embedding tokens")


async def _embed_batch(texts: list[str], kind: str) -> list[list[float]]:
    """One API call for all texts (OpenAI accepts up to 2048 inputs); vectors in input order."""
    if not texts:
        return []
    with logfire.span(
        "openai embedding {model}",
        model=EMBEDDING_MODEL,
        kind=kind,
        dimensions=EMBEDDING_DIMENSIONS,
        inputs=len(texts),
    ) as span:
        started = time.perf_counter()
        response = await _client().embeddings.create(
            model=EMBEDDING_MODEL,
            input=texts,
            dimensions=EMBEDDING_DIMENSIONS,  # 1536: the pgvector columns stay the same
        )
        tokens = response.usage.prompt_tokens if response.usage else 0
        cost = tokens * EMBEDDING_PRICE_PER_MILLION / 1e6
        span.set_attributes(
            {
                "input_tokens": tokens,
                "estimated_cost_usd": cost,
                "latency_ms": round((time.perf_counter() - started) * 1000),
            }
        )
        _tokens.add(tokens, {"model": EMBEDDING_MODEL, "kind": kind})
        add_embedding_tokens(tokens, cost)  # chat_turn totals
        vectors = [list(item.embedding) for item in sorted(response.data, key=lambda item: item.index)]
        if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
            raise ValueError("Embedding response was incomplete or had the wrong size")
        return vectors


async def _embed(text: str, kind: str) -> list[float]:
    return (await _embed_batch([text], kind))[0]


# Same signatures as before. OpenAI has no separate query/document modes; `kind` only labels
# the trace.
async def embed_document(text: str) -> list[float]:
    return await _embed(text, "document")


async def embed_query(text: str) -> list[float]:
    return await _embed(text, "query")


async def embed_many(texts: list[str], kind: str = "document") -> list[list[float]]:
    """Several texts in one API call (one round trip instead of one per text)."""
    return await _embed_batch(texts, kind)
