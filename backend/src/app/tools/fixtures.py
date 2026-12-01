"""Fixtures mode: Gmail, Notion and Jira searches read a fake workspace instead of the real APIs.

For the evaluation harness only (backend/eval). It is on when EVAL_FIXTURES_DIR is set, and it is
refused in production twice: Settings will not load with both set, and every load checks again.

The real tool code runs unchanged (Gmail's loosening query plan, Notion's title search and page
reads, Jira's JQL plan and person lookup, and their evidence conversion); only HTTP is replaced by
an httpx transport that emulates the small part of each API those tools call. The emulation is
deliberately plain: Gmail matches whole words (no stemming), Notion matches page titles only (as
its search API does), Jira matches words with a light plural stem in summary, description and
comments. Searches never touch a user's tokens, connections or the search cache.

Fixture files (YAML): workspace.yaml (the frozen "now" and the Jira people), gmail.yaml,
notion.yaml, jira.yaml. Every date is fixed, so time filters ("last 7 days") use the frozen now.
"""

import base64
import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

from app.agent.evidence import Evidence
from app.agent.plan import SearchStep, Source
from app.core.config import get_settings, is_production
from app.services.connections import JiraSite
from app.tools.gmail import search_gmail
from app.tools.jira import search_jira
from app.tools.notion import search_notion

FIXTURE_TOKEN = "fixtures-mode-not-a-token"
JIRA_SITE = JiraSite(id="fixture-cloud", url="https://halden.atlassian.example", name="Halden (fixtures)")
JIRA_STATUSES = ("To Do", "In Progress", "In Review", "Done")


class FixturesRefused(RuntimeError):
    """Fixtures mode was asked for where it must not run."""


@dataclass(frozen=True)
class Workspace:
    now: datetime
    emails: list[dict[str, Any]]
    pages: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    people: list[str]  # Jira users (display names)


def enabled() -> bool:
    return get_settings().eval_fixtures_dir is not None


def workspace() -> Workspace:
    settings = get_settings()
    if is_production(settings.environment):
        raise FixturesRefused("fixtures mode is never available in production")
    if settings.eval_fixtures_dir is None:
        raise FixturesRefused("fixtures mode is off (EVAL_FIXTURES_DIR is not set)")
    return load_workspace(settings.eval_fixtures_dir.resolve())


def today() -> date | None:
    """The fake workspace's date in fixtures mode (the planner's "today"), else None."""
    return workspace().now.date() if enabled() else None


def parse_time(value: Any) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@lru_cache
def load_workspace(directory: Path) -> Workspace:
    import yaml  # only needed in fixtures mode (the eval dependency group)

    def read(name: str) -> Any:
        return yaml.safe_load((directory / name).read_text(encoding="utf-8"))

    meta = read("workspace.yaml")
    return Workspace(
        now=parse_time(meta["now"]),
        emails=read("gmail.yaml"),
        pages=read("notion.yaml"),
        issues=read("jira.yaml"),
        people=[str(n) for n in meta["people"]],
    )


async def search(step: SearchStep, query_vector: list[float] | None = None) -> list[Evidence]:
    """One search step against the fake workspace, through the real tool code."""
    transport = httpx.MockTransport(FakeApis(workspace()).handle)
    if step.source == Source.GMAIL:
        return await search_gmail(step, FIXTURE_TOKEN, transport=transport)
    if step.source == Source.NOTION:
        return await search_notion(step, FIXTURE_TOKEN, transport=transport, query_vector=query_vector)
    return await search_jira(step, FIXTURE_TOKEN, JIRA_SITE, transport=transport)


# ---------- text matching ----------

_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def stem(word: str) -> str:
    """Plural only ("blockers" -> "blocker"), roughly what Jira's analyzer adds over exact words."""
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def contains_phrase(haystack: list[str], phrase: list[str]) -> bool:
    if not phrase:
        return True
    size = len(phrase)
    return any(haystack[i : i + size] == phrase for i in range(len(haystack) - size + 1))


# ---------- Gmail ----------

_GMAIL_PART = re.compile(r'"[^"]*"|\{[^}]*\}|\S+')
_NEWER_THAN = re.compile(r"newer_than:(\d+)([dmy])")
_UNIT_DAYS = {"d": 1, "m": 30, "y": 365}


def gmail_matches(query: str, email: dict[str, Any], now: datetime) -> bool:
    """The Gmail search syntax build_query_plan produces: words, "phrases", {any of}, newer_than."""
    fields = " ".join(str(email.get(k) or "") for k in ("subject", "from", "to", "cc", "body"))
    text = words(fields)
    for part in _GMAIL_PART.findall(query):
        newer = _NEWER_THAN.fullmatch(part)
        if newer:
            days = int(newer.group(1)) * _UNIT_DAYS[newer.group(2)]
            if parse_time(email["date"]) < now - timedelta(days=days):
                return False
        elif part.startswith("{"):
            if not any(contains_phrase(text, words(w)) for w in part.strip("{}").split() if words(w)):
                return False
        elif not contains_phrase(text, words(part)):
            return False
    return True


def gmail_message(email: dict[str, Any]) -> dict[str, Any]:
    """The API's format=full shape: headers and a base64url text/plain body."""
    body = str(email["body"])
    headers = [
        {"name": "Subject", "value": email["subject"]},
        {"name": "From", "value": email["from"]},
        {"name": "To", "value": email["to"]},
    ]
    if email.get("cc"):
        headers.append({"name": "Cc", "value": email["cc"]})
    sent = parse_time(email["date"])
    return {
        "id": email["id"],
        "internalDate": str(int(sent.timestamp() * 1000)),
        "snippet": " ".join(body.split())[:200],
        "payload": {
            "mimeType": "text/plain",
            "headers": headers,
            "body": {"data": base64.urlsafe_b64encode(body.encode("utf-8")).decode("ascii")},
        },
    }


# ---------- Notion ----------


def notion_title_matches(query: str, title: str) -> bool:
    """Notion's search API compares the query with page titles: every query word must appear.
    An empty query matches every page (it lists what the integration can see)."""
    title_words = {stem(w) for w in words(title)}
    query_words = [stem(w) for w in words(query)]
    return all(w in title_words for w in query_words)


def notion_page(page: dict[str, Any]) -> dict[str, Any]:
    return {
        "object": "page",
        "id": page["id"],
        "url": f"https://www.notion.so/halden/{page['id']}",
        "in_trash": False,
        "last_edited_time": parse_time(page["last_edited"]).isoformat().replace("+00:00", "Z"),
        "properties": {"title": {"type": "title", "title": [{"plain_text": page["title"]}]}},
    }


# ---------- Jira ----------


class JqlError(ValueError):
    """A clause this emulation (or Jira) does not accept: answered with HTTP 400, as Jira does."""


def split_top_level(text: str, separator: str) -> list[str]:
    """Split on `separator` outside quotes and parentheses."""
    parts: list[str] = []
    depth, quoted, escaped, start, i = 0, False, False, 0, 0
    while i < len(text):
        ch = text[i]
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == '"':
            quoted = not quoted
        elif not quoted and ch == "(":
            depth += 1
        elif not quoted and ch == ")":
            depth -= 1
        elif not quoted and depth == 0 and text.startswith(separator, i):
            parts.append(text[start:i])
            i += len(separator)
            start = i
            continue
        i += 1
    parts.append(text[start:])
    return [p.strip() for p in parts]


def _wrapped(clause: str) -> bool:
    """True when the outer parentheses enclose the whole clause."""
    if not (clause.startswith("(") and clause.endswith(")")):
        return False
    depth, quoted, escaped = 0, False, False
    for i, ch in enumerate(clause):
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == '"':
            quoted = not quoted
        elif not quoted and ch == "(":
            depth += 1
        elif not quoted and ch == ")":
            depth -= 1
            if depth == 0 and i != len(clause) - 1:
                return False
    return True


_JQL_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')


def jql_unquote(literal: str) -> str:
    return re.sub(r"\\(.)", r"\1", literal)


def _issue_words(issue: dict[str, Any]) -> list[str]:
    comments = " ".join(str(c) for c in issue.get("comments") or [])
    return [stem(w) for w in words(f"{issue['summary']} {issue.get('description') or ''} {comments}")]


def jql_matches(jql: str, issue: dict[str, Any], now: datetime) -> bool:
    query = jql.split(" ORDER BY ")[0]
    return all(_clause_matches(c, issue, now) for c in split_top_level(query, " AND "))


def _clause_matches(clause: str, issue: dict[str, Any], now: datetime) -> bool:
    if _wrapped(clause):
        return any(_clause_matches(c, issue, now) for c in split_top_level(clause[1:-1], " OR "))
    if clause.startswith("text ~ "):
        found = _JQL_STRING.fullmatch(clause.removeprefix("text ~ "))
        if not found:
            raise JqlError(f"bad text clause: {clause}")
        value = jql_unquote(found.group(1))
        target = [stem(w) for w in words(value)]
        text = _issue_words(issue)
        if value.startswith('"') and value.endswith('"'):
            return contains_phrase(text, target)
        return all(w in text for w in target)
    if clause.startswith("statusCategory = "):
        found = _JQL_STRING.fullmatch(clause.removeprefix("statusCategory = "))
        if not found:
            raise JqlError(f"bad status category clause: {clause}")
        return bool(_status_category(issue["status"]) == jql_unquote(found.group(1)))
    if clause.startswith("status = "):
        found = _JQL_STRING.fullmatch(clause.removeprefix("status = "))
        if not found:
            raise JqlError(f"bad status clause: {clause}")
        name = jql_unquote(found.group(1)).lower()
        if name not in {s.lower() for s in JIRA_STATUSES}:
            raise JqlError(f"The value '{name}' does not exist for the field 'status'.")
        return bool(issue["status"].lower() == name)
    person = re.fullmatch(r"(assignee|reporter) in \((.*)\)", clause)
    if person:
        ids = {jql_unquote(v) for v in _JQL_STRING.findall(person.group(2))}
        return _account_id(issue.get(person.group(1))) in ids
    updated = re.fullmatch(r"updated >= -(\d+)d", clause)
    if updated:
        return parse_time(issue["updated"]) >= now - timedelta(days=int(updated.group(1)))
    raise JqlError(f"unsupported clause: {clause}")


def _status_category(status: str) -> str:
    return {"to do": "To Do", "done": "Done"}.get(status.lower(), "In Progress")


def _account_id(name: str | None) -> str | None:
    return f"acct-{'-'.join(words(name))}" if name else None


def _adf(text: str) -> dict[str, Any]:
    paragraphs = []
    for block in text.strip().split("\n\n"):
        content: list[dict[str, Any]] = []
        for n, line in enumerate(block.split("\n")):
            if n:
                content.append({"type": "hardBreak"})
            content.append({"type": "text", "text": line})
        paragraphs.append({"type": "paragraph", "content": content})
    return {"type": "doc", "version": 1, "content": paragraphs}


def jira_issue(issue: dict[str, Any]) -> dict[str, Any]:
    assignee = issue.get("assignee")
    return {
        "key": issue["key"],
        "fields": {
            "summary": issue["summary"],
            "status": {"name": issue["status"], "statusCategory": {"name": _status_category(issue["status"])}},
            "assignee": {"displayName": assignee, "accountId": _account_id(assignee)} if assignee else None,
            "updated": parse_time(issue["updated"]).strftime("%Y-%m-%dT%H:%M:%S.000%z"),
            "description": _adf(issue.get("description") or ""),
        },
    }


# ---------- the fake APIs ----------


class FakeApis:
    """Answers the requests the Gmail, Notion and Jira tools make, from the workspace."""

    def __init__(self, ws: Workspace) -> None:
        self.ws = ws

    def handle(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        if host == "gmail.googleapis.com":
            return self._gmail(request, path)
        if host == "api.notion.com":
            return self._notion(request, path)
        if host == "api.atlassian.com":
            return self._jira(request, path)
        return httpx.Response(404, json={"error": "unknown host"})

    def _gmail(self, request: httpx.Request, path: str) -> httpx.Response:
        if path.endswith("/messages"):
            query = request.url.params.get("q", "")
            limit = int(request.url.params.get("maxResults", "10"))
            found = [e for e in self.ws.emails if gmail_matches(query, e, self.ws.now)]
            found.sort(key=lambda e: parse_time(e["date"]), reverse=True)  # Gmail: newest first
            return httpx.Response(200, json={"messages": [{"id": e["id"]} for e in found[:limit]]})
        message_id = path.rsplit("/", 1)[-1]
        for email in self.ws.emails:
            if email["id"] == message_id:
                return httpx.Response(200, json=gmail_message(email))
        return httpx.Response(404, json={"error": "not found"})

    def _notion(self, request: httpx.Request, path: str) -> httpx.Response:
        if path == "/v1/search":
            body = json.loads(request.content or b"{}")
            limit = int(body.get("page_size", 10))
            found = [p for p in self.ws.pages if notion_title_matches(str(body.get("query", "")), p["title"])]
            found.sort(key=lambda p: parse_time(p["last_edited"]), reverse=True)
            return httpx.Response(200, json={"results": [notion_page(p) for p in found[:limit]]})
        page_id = path.removeprefix("/v1/pages/").removesuffix("/markdown")
        for page in self.ws.pages:
            if page["id"] == page_id:
                return httpx.Response(200, json={"markdown": page["content"]})
        return httpx.Response(404, json={"object": "error"})

    def _jira(self, request: httpx.Request, path: str) -> httpx.Response:
        if path.endswith("/rest/api/3/user/search"):
            query = words(request.url.params.get("query", ""))
            people = [
                {"accountId": _account_id(name), "accountType": "atlassian", "displayName": name}
                for name in self.ws.people
                if query and all(any(n.startswith(q) for n in words(name)) for q in query)
            ]
            return httpx.Response(200, json=people[: int(request.url.params.get("maxResults", "3"))])
        if path.endswith("/rest/api/3/search/jql"):
            jql = request.url.params.get("jql", "")
            limit = int(request.url.params.get("maxResults", "10"))
            try:
                found = [i for i in self.ws.issues if jql_matches(jql, i, self.ws.now)]
            except JqlError as exc:
                return httpx.Response(400, json={"errorMessages": [str(exc)]})
            found.sort(key=lambda i: parse_time(i["updated"]), reverse=True)
            return httpx.Response(200, json={"issues": [jira_issue(i) for i in found[:limit]]})
        if "/rest/api/3/issue/" in path:
            key = path.rsplit("/", 1)[-1]
            for issue in self.ws.issues:
                if issue["key"] == key:
                    return httpx.Response(200, json=jira_issue(issue))
            return httpx.Response(404, json={"errorMessages": ["Issue does not exist or you do not have permission to see it."]})
        return httpx.Response(404, json={"errorMessages": ["not found"]})
