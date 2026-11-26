import asyncio
import html
from datetime import UTC, datetime

import structlog
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app.agent.evidence import Evidence
from app.agent.plan import SearchStep, Source, TimeRange

log = structlog.get_logger()

MAX_RESULTS = 10
TIME_FILTERS = {
    TimeRange.LAST_24_HOURS: "newer_than:1d",
    TimeRange.LAST_7_DAYS: "newer_than:7d",
    TimeRange.LAST_30_DAYS: "newer_than:30d",
}




def build_query(step: SearchStep) -> str:
    terms: list[str] = []
    for word in [*step.keywords, step.person or ""]:
        cleaned = word.replace('"', "").strip()
        if cleaned:
            terms.append(f'"{cleaned}"')
    if not terms:
        return ""
    time_filter = TIME_FILTERS.get(step.time_range)
    if time_filter:
        terms.append(time_filter)
    return " ".join(terms)


def _search_sync(creds: Credentials, query: str) -> list[Evidence]:
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    listing = (
        service.users()
        .messages()
        .list(userId="me", q=query, maxResults=MAX_RESULTS)
        .execute()
    )

    results: list[Evidence] = []
    for item in listing.get("messages", []):
        msg = (
            service.users()
            .messages()
            .get(
                userId="me",
                id=item["id"],
                format="metadata",
                metadataHeaders=["Subject", "From"],
            )
            .execute()
        )
        headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
        sent = msg.get("internalDate")
        results.append(
            Evidence(
                ref=f"gmail:{msg['id']}",
                source=Source.GMAIL,
                title=headers.get("Subject", "(no subject)"),
                snippet=html.unescape(msg.get("snippet", "")),
                url=f"https://mail.google.com/mail/u/0/#all/{msg['id']}",
                author=headers.get("From"),
                timestamp=(
                    datetime.fromtimestamp(int(sent) / 1000, tz=UTC) if sent else None
                ),
            )
        )
    return results


async def search_gmail(step: SearchStep, creds: Credentials) -> list[Evidence]:
    query = build_query(step)
    if not query:
        return []
    log.info("gmail_search", query=query)
    return await asyncio.to_thread(_search_sync, creds, query)