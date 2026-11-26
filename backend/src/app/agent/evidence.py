from datetime import datetime

from pydantic import BaseModel

from app.agent.plan import Source


class Evidence(BaseModel):
    ref: str
    source: Source
    title: str
    snippet: str
    url: str
    author: str | None
    timestamp: datetime | None
    cite_id: str | None = None


def format_evidence(items: list[Evidence]) -> str:
    if not items:
        return "(none)"
    blocks = []
    for e in items:
        when = e.timestamp.date().isoformat() if e.timestamp else "unknown date"
        blocks.append(
            f"[{e.cite_id}] {e.title} (from {e.author or 'unknown'}, {when})\n"
            f"{e.snippet}\nURL: {e.url}"
        )
    return "\n\n".join(blocks)