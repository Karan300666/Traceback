import uuid
from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Memory, MemoryType
from app.services.embeddings import embed_query

MAX_MEMORIES = 5


class RecalledMemory(BaseModel):
    text: str
    type: MemoryType
    similarity: float


async def recall_memories(
    session: AsyncSession,
    user_id: uuid.UUID,
    query: str,
    min_similarity: float | None = None,
    *,
    query_vector: list[float] | None = None,
) -> list[RecalledMemory]:
    """query_vector: the query's embedding when the caller already has it (the router embeds
    the question), which saves an embedding call."""
    threshold = (
        get_settings().memory_min_similarity if min_similarity is None else min_similarity
    )
    if query_vector is None:
        query_vector = await embed_query(query)
    distance = Memory.embedding.cosine_distance(query_vector)  # type: ignore[attr-defined]

    stmt = (
        select(Memory, distance.label("distance"))
        .where(Memory.user_id == user_id)
        .where(or_(Memory.expires_at.is_(None), Memory.expires_at > datetime.now(UTC)))
        .order_by(distance)
        .limit(MAX_MEMORIES)
    )
    rows = (await session.execute(stmt)).all()

    recalled = [
        RecalledMemory(text=m.text, type=m.type, similarity=1.0 - float(d))
        for m, d in rows
    ]
    return [r for r in recalled if r.similarity >= threshold]