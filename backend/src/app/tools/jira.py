"""Jira search.

The model never writes JQL: build_jql_plan() builds it from the planner's structured fields
(keywords, status, person, time range). Search words are reduced to safe characters and every
value is quoted and escaped. Requests go to the enhanced search endpoint
GET https://api.atlassian.com/ex/jira/{cloudId}/rest/api/3/search/jql, which requires a bounded
query, so every query has at least one restriction.

Text search never matches issue keys, so keywords that are keys ("KST-118") are read directly
with GET /rest/api/3/issue/{key} (a key that does not exist is a 404 there, while JQL
`key = ...` would fail the whole query).
"""

import asyncio
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import httpx
import structlog

from app.agent.evidence import Evidence
from app.agent.plan import SearchStep, Source, TimeRange
from app.services.connections import JiraSite

log = structlog.get_logger()

API_BASE = "https://api.atlassian.com/ex/jira/{cloud_id}"
SEARCH_PATH = "/rest/api/3/search/jql"
USER_SEARCH_PATH = "/rest/api/3/user/search"
ISSUE_PATH = "/rest/api/3/issue/{key}"
FIELDS = "summary,status,assignee,updated,description"
MAX_RESULTS = 10  # per query
MAX_ISSUES = 12  # per search; ranking keeps the relevant ones
MIN_RESULTS = 3  # loosen the search until at least this many issues are found
MAX_DESCRIPTION_CHARS = 1000
MAX_PEOPLE = 3
MAX_KEYS = 3  # issues read by key per search
_MAX_RELAXED_WORDS = 4
TIMEOUT = 15.0

DEFAULT_BOUND = "updated >= -90d"  # used when nothing else restricts the query
TIME_CLAUSES = {
    TimeRange.LAST_24_HOURS: "updated >= -1d",
    TimeRange.LAST_7_DAYS: "updated >= -7d",
    TimeRange.LAST_30_DAYS: "updated >= -30d",
}
# Plain-language statuses map to Jira's three fixed status categories; anything else is
# matched as an exact status name (and falls back to a text search if Jira does not know it).
STATUS_CATEGORIES = {
    "done": "Done", "closed": "Done", "resolved": "Done", "complete": "Done", "completed": "Done",
    "finished": "Done", "fixed": "Done",
    "in progress": "In Progress", "ongoing": "In Progress", "doing": "In Progress",
    "started": "In Progress", "active": "In Progress", "in review": "In Progress",
    "to do": "To Do", "todo": "To Do", "open": "To Do", "backlog": "To Do", "new": "To Do",
    "not started": "To Do", "pending": "To Do",
}

# Keep letters, digits, "_", ".", "@" and "-": everything else (quotes, backslashes, brackets,
# wildcards, boolean and fuzzy operators) is dropped, so no search word can change the query.
_UNSAFE = re.compile(r"[^\w.@-]+")
# A Jira issue key: project key (a letter, then letters, digits or "_") and a number. Nothing
# else can reach the request path.
_ISSUE_KEY = re.compile(r"[A-Z][A-Z0-9_]{0,9}-[1-9][0-9]{0,6}")


def issue_keys(keywords: Sequence[str]) -> list[str]:
    """Issue keys among the keywords ("kst-118" or "KST-118, KST-121"), upper-cased."""
    keys: list[str] = []
    for keyword in keywords:
        for token in re.split(r"[\s,;()\[\]]+", keyword):
            token = token.strip(".:").upper()
            if _ISSUE_KEY.fullmatch(token) and token not in keys:
                keys.append(token)
    return keys[:MAX_KEYS]


def without_keys(keywords: Sequence[str]) -> list[str]:
    """The keywords with issue keys removed (text search would never match them)."""
    rest = []
    for keyword in keywords:
        words = [w for w in keyword.split() if not _ISSUE_KEY.fullmatch(w.strip(".,:;()[]").upper())]
        if words:
            rest.append(" ".join(words))
    return rest


def jql_string(value: str) -> str:
    """A JQL string literal: double-quoted, with backslashes and quotes escaped."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def safe_words(text: str) -> list[str]:
    words = []
    for raw in _UNSAFE.sub(" ", text).split():
        word = raw.strip(".-")  # a leading "-" would mean NOT in text search
        if word:  # single characters stay: "Project X", "v2"
            # Jira text search is case-insensitive; lowercase also defuses AND / OR / NOT,
            # which the text syntax treats as operators only in upper case.
            words.append(word.lower())
    return words


def _text_clause(words: Sequence[str]) -> str:
    """text ~ for one word, or for an exact phrase (inner quotes escaped, as the JQL docs show)."""
    value = words[0] if len(words) == 1 else '"' + " ".join(words) + '"'
    return f"text ~ {jql_string(value)}"


def status_clause(status: str) -> tuple[str, bool]:
    """(clause, is_category). Categories always exist; a custom status name may not."""
    normalized = " ".join(status.lower().replace("_", " ").replace("-", " ").split())
    category = STATUS_CATEGORIES.get(normalized)
    if category:
        return f"statusCategory = {jql_string(category)}", True
    return f"status = {jql_string(status.strip()[:60])}", False


def person_clause(account_ids: Sequence[str]) -> str:
    ids = ", ".join(jql_string(i) for i in account_ids)
    return f"(assignee in ({ids}) OR reporter in ({ids}))"


def build_jql_plan(
    step: SearchStep,
    account_ids: Sequence[str] = (),
    *,
    status_as_text: bool = False,
) -> list[list[str]]:
    """JQL queries from strict to loose, in groups; the caller stops once it has enough.

    1. all keywords (phrases kept together)  2. all individual words
    3. every combination with one word left out  4. any word
    -- then the same without the time filter, if one was set --
    """
    terms = [w for w in (safe_words(k) for k in step.keywords) if w]
    words = list(dict.fromkeys(w for term in terms for w in term))
    fixed: list[str] = []
    if step.status:
        clause, is_category = status_clause(step.status)
        if status_as_text and not is_category:
            status_words = safe_words(step.status)
            if status_words:
                terms.append(status_words)
                words = list(dict.fromkeys([*words, *status_words]))
        else:
            fixed.append(clause)
    if step.person:
        if account_ids:
            fixed.append(person_clause(account_ids))
        elif safe_words(step.person):
            terms.append(safe_words(step.person))  # unknown person: search the name as text
            words = list(dict.fromkeys([*words, *safe_words(step.person)]))
    time_clause = TIME_CLAUSES.get(step.time_range)

    def jql(text: list[str], with_time: bool) -> str:
        clauses = [*text, *fixed]
        if with_time and time_clause:
            clauses.append(time_clause)
        if not clauses:
            clauses.append(DEFAULT_BOUND)  # the search endpoint requires a bounded query
        return " AND ".join(clauses) + " ORDER BY updated DESC"

    groups: list[list[str]] = []
    seen: set[str] = set()

    def add(queries: list[str]) -> None:
        fresh = [q for q in queries if q not in seen]
        seen.update(fresh)
        if fresh:
            groups.append(fresh)

    for with_time in ([True, False] if time_clause else [False]):
        add([jql([_text_clause(t) for t in terms], with_time)])
        add([jql([_text_clause([w]) for w in words], with_time)])
        if len(words) >= 3:
            relaxed = words[:_MAX_RELAXED_WORDS]
            add([jql([_text_clause([w]) for w in relaxed if w != left_out], with_time) for left_out in relaxed])
        if len(words) > 1:
            add([jql(["(" + " OR ".join(_text_clause([w]) for w in words) + ")"], with_time)])
    return groups


def adf_to_text(node: Any) -> str:
    """Plain text from an Atlassian Document Format value (how v3 returns descriptions)."""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(adf_to_text(n) for n in node)
    if not isinstance(node, dict):
        return ""
    kind = node.get("type")
    attrs = node.get("attrs") or {}
    if kind == "text":
        return str(node.get("text", ""))
    if kind == "hardBreak":
        return "\n"
    if kind in ("mention", "emoji"):
        return str(attrs.get("text") or attrs.get("shortName") or "")
    if kind in ("inlineCard", "blockCard"):
        return str(attrs.get("url", ""))
    inner = adf_to_text(node.get("content", []))
    if kind in ("paragraph", "heading", "listItem", "codeBlock", "blockquote", "rule", "panel", "tableRow"):
        return inner + "\n"
    return inner


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def to_evidence(issue: dict[str, Any], site: JiraSite) -> Evidence:
    key = str(issue["key"])
    fields = issue.get("fields") or {}
    status = ((fields.get("status") or {}).get("name")) or "Unknown"
    assignee = (fields.get("assignee") or {}).get("displayName")
    description = re.sub(r"\n{3,}", "\n\n", adf_to_text(fields.get("description"))).strip()
    snippet = f"Status: {status}. Assignee: {assignee or 'Unassigned'}."
    if description:
        snippet += "\n" + description[:MAX_DESCRIPTION_CHARS]
    return Evidence(
        ref=f"jira:{key}",
        source=Source.JIRA,
        title=f"{key}: {fields.get('summary') or '(no summary)'}",
        snippet=snippet,
        url=f"{site.url}/browse/{key}",
        author=assignee,
        timestamp=_parse_time(fields.get("updated")),
    )


async def _find_people(client: httpx.AsyncClient, name: str) -> list[str]:
    """Account ids for a name (JQL needs account ids, not names). Empty if none or not allowed."""
    try:
        response = await client.get(USER_SEARCH_PATH, params={"query": name, "maxResults": MAX_PEOPLE})
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            raise
        return []
    except httpx.HTTPError:
        return []
    return [
        str(u["accountId"]) for u in response.json()
        if u.get("accountId") and u.get("accountType", "atlassian") == "atlassian"
    ][:MAX_PEOPLE]


async def _issue_by_key(client: httpx.AsyncClient, key: str) -> dict[str, Any] | None:
    """The issue, or None if it does not exist or cannot be seen (404, 403) or the key is
    refused (400). A 401 is raised so the caller can refresh the token."""
    try:
        response = await client.get(ISSUE_PATH.format(key=key), params={"fields": FIELDS})
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            raise
        return None
    issue: dict[str, Any] = response.json()
    return issue if issue.get("key") else None


async def _run(client: httpx.AsyncClient, plan: list[list[str]]) -> tuple[list[dict[str, Any]], int]:
    issues: dict[str, dict[str, Any]] = {}
    queries = 0
    for group in plan:
        for jql in group:
            queries += 1
            response = await client.get(
                SEARCH_PATH, params={"jql": jql, "fields": FIELDS, "maxResults": MAX_RESULTS}
            )
            response.raise_for_status()
            for issue in response.json().get("issues", []):
                issues.setdefault(str(issue.get("key")), issue)
        if len(issues) >= MIN_RESULTS:
            break
    return list(issues.values())[:MAX_ISSUES], queries


async def search_jira(
    step: SearchStep, token: str, site: JiraSite, transport: httpx.AsyncBaseTransport | None = None
) -> list[Evidence]:
    """Raises httpx.HTTPStatusError on 401 so the caller can refresh the token once."""
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    base = API_BASE.format(cloud_id=site.id)
    keys = issue_keys(step.keywords)
    async with httpx.AsyncClient(base_url=base, headers=headers, timeout=TIMEOUT, transport=transport) as client:
        keyed = [i for i in await asyncio.gather(*(_issue_by_key(client, k) for k in keys)) if i]
        text_step = step
        if keyed:
            text_step = step.model_copy(update={"keywords": without_keys(step.keywords)})
        # Only keys were asked for, and they were found: no text search to add.
        only_keys = keyed and not (
            text_step.keywords or step.status or step.person or step.time_range in TIME_CLAUSES
        )
        issues: list[dict[str, Any]] = []
        queries = 0
        account_ids: list[str] = []
        if not only_keys:
            account_ids = await _find_people(client, step.person) if step.person else []
            custom_status = bool(step.status) and not status_clause(step.status or "")[1]
            try:
                issues, queries = await _run(client, build_jql_plan(text_step, account_ids))
            except httpx.HTTPStatusError as exc:
                # 400: usually a status name this Jira does not have. Search it as text instead.
                if exc.response.status_code != 400 or not custom_status:
                    raise
                issues, queries = await _run(client, build_jql_plan(text_step, account_ids, status_as_text=True))
    merged = {str(i.get("key")): i for i in [*keyed, *issues]}  # issues asked for by key come first
    # Counts only: keywords come from the user's question.
    log.info(
        "jira_search",
        queries_used=queries,
        keys_found=len(keyed),
        people_matched=len(account_ids),
        results=len(merged),
    )
    return [to_evidence(issue, site) for issue in list(merged.values())[:MAX_ISSUES]]
