import asyncio
import base64
import html
import re
from datetime import UTC, datetime
from typing import Any

import structlog
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app.agent.evidence import Evidence
from app.agent.plan import SearchStep, Source, TimeRange

log = structlog.get_logger()

MAX_RESULTS = 10  # per query
MAX_FETCHED = 12  # emails read in full per search step; ranking then keeps the relevant ones
# The search loosens step by step until it has found at least this many emails.
MIN_PRECISE_RESULTS = 3
MAX_BODY_CHARS = 1500
TIME_FILTERS = {
    TimeRange.LAST_24_HOURS: "newer_than:1d",
    TimeRange.LAST_7_DAYS: "newer_than:7d",
    TimeRange.LAST_30_DAYS: "newer_than:30d",
}

_TAG = re.compile(r"<[^>]+>")
_HIDDEN = re.compile(r"<(script|style|head)\b.*?</\1>", re.IGNORECASE | re.DOTALL)
_BLOCK = re.compile(r"<(br|/p|/div|/tr|/li|/h[1-6])\b[^>]*>", re.IGNORECASE)
# Where a reply starts quoting the earlier message ("On Mon, Priya wrote:", "-----Original Message-----").
# Forwarded messages are kept: their forwarded part is usually the content that matters.
_QUOTE_START = re.compile(
    r"^(On .{1,200}wrote:|-{2,}\s*Original Message\s*-{2,})\s*$", re.MULTILINE | re.IGNORECASE
)


def _term(word: str) -> str | None:
    cleaned = " ".join(word.replace('"', " ").replace("{", " ").replace("}", " ").split())
    if not cleaned:
        return None
    # Quote only phrases: a quoted single word stops Gmail from matching it normally.
    return f'"{cleaned}"' if " " in cleaned else cleaned


# (query, how many results to take from it)
QueryGroup = list[tuple[str, int]]

_MAX_RELAXED_WORDS = 4  # caps the "one word left out" searches at 4 queries


def _words(keywords: list[str]) -> list[str]:
    """The individual words of all keywords, so a phrase can also match word by word."""
    words: list[str] = []
    for keyword in keywords:
        for word in keyword.replace('"', " ").split():
            if len(word) > 1 and word.lower() not in (w.lower() for w in words):
                words.append(word)
    return words


def build_query_plan(step: SearchStep) -> list[QueryGroup]:
    """Searches from strict to loose. The caller stops after the first group that, with the
    earlier ones, finds enough emails. A named person is always required.

    1. all keywords (phrases kept together)
    2. all individual words
    3. every combination with one word left out (the planner often adds a word the email lacks)
    -- 1-3 again without the time filter: it applies to when an email was SENT, and invites
       for a meeting or class usually arrive days before it --
    4. any word, with and then without the time filter
    """
    terms = list(dict.fromkeys(t for t in (_term(k) for k in step.keywords) if t))
    words = _words(terms)
    person = _term(step.person or "")
    if not terms and not person:
        return []
    time_filter = TIME_FILTERS.get(step.time_range)

    def query(parts: list[str], with_time: bool) -> str:
        extra = [person] if person else []
        if with_time and time_filter:
            extra.append(time_filter)
        return " ".join([*parts, *extra])

    groups: list[QueryGroup] = []
    seen: set[str] = set()

    def add(group: QueryGroup) -> None:
        fresh = [(q, n) for q, n in group if q not in seen]
        seen.update(q for q, _ in fresh)
        if fresh:
            groups.append(fresh)

    for with_time in ([True, False] if time_filter else [False]):
        add([(query(terms, with_time), MAX_RESULTS)])
        add([(query(words, with_time), MAX_RESULTS)])
        if len(words) >= 3:
            relaxed = words[:_MAX_RELAXED_WORDS]
            add([(query([w for w in relaxed if w != left_out], with_time), 5) for left_out in relaxed])
    if len(words) > 1:
        any_word = "{" + " ".join(words) + "}"
        for with_time in ([True, False] if time_filter else [False]):
            add([(query([any_word], with_time), MAX_RESULTS)])
    return groups


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _parts(payload: dict[str, Any]) -> list[dict[str, Any]]:
    stack, found = [payload], []
    while stack:
        part = stack.pop()
        found.append(part)
        stack.extend(part.get("parts") or [])
    return found


def _html_to_text(markup: str) -> str:
    text = _HIDDEN.sub(" ", markup)
    text = _BLOCK.sub("\n", text)
    return html.unescape(_TAG.sub(" ", text))


def body_text(payload: dict[str, Any]) -> str:
    """The message's own text: plain part preferred, else HTML without tags; quoted replies cut."""
    plain = html_part = None
    for part in _parts(payload):
        data = (part.get("body") or {}).get("data")
        if not data or part.get("filename"):  # skip attachments
            continue
        mime = part.get("mimeType", "")
        if mime == "text/plain" and plain is None:
            plain = _decode(data)
        elif mime == "text/html" and html_part is None:
            html_part = _decode(data)
    text = plain if plain is not None else _html_to_text(html_part) if html_part else ""
    quote = _QUOTE_START.search(text)
    if quote and quote.start() > 0:
        text = text[: quote.start()]
    lines = [line.strip() for line in text.splitlines() if not line.lstrip().startswith(">")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text[:MAX_BODY_CHARS]


def _search_sync(creds: Credentials, plan: list[QueryGroup]) -> list[Evidence]:
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    ids: list[str] = []
    groups_used = queries_used = 0
    for group in plan:
        groups_used += 1
        for q, limit in group:
            queries_used += 1
            listing = service.users().messages().list(userId="me", q=q, maxResults=limit).execute()
            for item in listing.get("messages", []):
                if item["id"] not in ids:
                    ids.append(item["id"])
        if len(ids) >= MIN_PRECISE_RESULTS:
            break
    ids = ids[:MAX_FETCHED]

    results: list[Evidence] = []
    for message_id in ids:
        msg = service.users().messages().get(userId="me", id=message_id, format="full").execute()
        payload = msg.get("payload", {})
        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        sent = msg.get("internalDate")
        results.append(
            Evidence(
                ref=f"gmail:{msg['id']}",
                source=Source.GMAIL,
                title=headers.get("subject") or "(no subject)",
                snippet=body_text(payload) or html.unescape(msg.get("snippet", "")),
                url=f"https://mail.google.com/mail/u/0/#all/{msg['id']}",
                author=headers.get("from"),
                timestamp=datetime.fromtimestamp(int(sent) / 1000, tz=UTC) if sent else None,
            )
        )
    # Counts only: the search terms come from the user's question.
    log.info(
        "gmail_search", groups_used=groups_used, groups_available=len(plan), queries_used=queries_used,
        results=len(results),
    )
    return results


async def search_gmail(step: SearchStep, creds: Credentials) -> list[Evidence]:
    plan = build_query_plan(step)
    if not plan:
        return []
    return await asyncio.to_thread(_search_sync, creds, plan)
