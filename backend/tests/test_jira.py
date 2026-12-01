"""Jira: JQL building, search with mocked HTTP, token rotation, site choice and ownership."""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.agent.plan import SearchStep, Source, TimeRange
from app.core.config import get_settings
from app.core.crypto import decrypt, encrypt
from app.db.models import Connection, ConnectionStatus, Provider
from app.db.session import SessionLocal
from app.services import connections
from app.services.connections import JiraSite
from app.tools import jira
from app.tools.jira import (
    adf_to_text,
    build_jql_plan,
    jql_string,
    safe_words,
    status_clause,
    to_evidence,
)

SITE = JiraSite(id="cloud-1", url="https://acme.atlassian.net", name="Acme")
Handler = Callable[[httpx.Request], httpx.Response]


def _step(keywords: list[str] | None = None, status: str | None = None, person: str | None = None,
          time_range: TimeRange = TimeRange.ANY) -> SearchStep:
    return SearchStep(source=Source.JIRA, keywords=keywords or [], status=status, person=person, time_range=time_range)


# ---------- mocked HTTP ----------


class Recorded(list[httpx.Request]):
    """The requests made, plus the mocked routes (URL prefix -> handler)."""

    def __init__(self) -> None:
        super().__init__()
        self.routes: dict[str, Handler] = {}


@pytest.fixture
def http(monkeypatch: pytest.MonkeyPatch) -> Iterator[Recorded]:
    """Route every outgoing httpx call through the mocked routes; record the requests."""
    seen = Recorded()
    routes = seen.routes
    real = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        for prefix, respond in routes.items():
            if str(request.url).startswith(prefix):
                return respond(request)
        return httpx.Response(404, json={"error": "unmocked"})

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        if kwargs.get("transport") is None:  # the ASGI test client keeps its own
            kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    yield seen


def _route(http: list[httpx.Request], prefix: str, respond: Handler) -> None:
    assert isinstance(http, Recorded)
    http.routes[prefix] = respond


def _issue(key: str, summary: str = "Fix login", status: str = "In Progress") -> dict[str, Any]:
    return {"key": key, "fields": {
        "summary": summary, "status": {"name": status}, "assignee": {"displayName": "Priya"},
        "updated": "2026-11-27T10:15:30.123+0000",
        "description": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Steps"}]}]},
    }}


# ---------- JQL building ----------


def test_values_are_quoted_and_escaped() -> None:
    assert jql_string('a"b\\c') == '"a\\"b\\\\c"'
    assert status_clause('Wait "for" QA\\') == ('status = "Wait \\"for\\" QA\\\\"', False)


def test_search_words_cannot_change_the_query() -> None:
    hostile = 'login" OR project = SECRET) AND (text ~ "x* -y ^2 \\ ORDER BY'
    words = safe_words(hostile)
    assert all(ch not in "".join(words) for ch in '"()\\*^=~')
    assert "or" in words and "OR" not in words  # operators lowercased into plain words
    jql = build_jql_plan(_step([hostile]))[0][0]
    # Exactly one text clause plus the ORDER BY we add: the input stayed inside one string.
    assert jql.count("text ~ ") == 1 and jql.endswith(" ORDER BY updated DESC")


def test_phrase_and_words() -> None:
    plan = build_jql_plan(_step(["Project X", "deadline"]))
    assert plan[0] == ['text ~ "\\"project x\\"" AND text ~ "deadline" ORDER BY updated DESC']
    assert plan[1] == ['text ~ "project" AND text ~ "x" AND text ~ "deadline" ORDER BY updated DESC']


@pytest.mark.parametrize(("status", "clause"), [
    ("done", 'statusCategory = "Done"'), ("Closed", 'statusCategory = "Done"'),
    ("in progress", 'statusCategory = "In Progress"'), ("in_progress", 'statusCategory = "In Progress"'),
    ("To-Do", 'statusCategory = "To Do"'), ("backlog", 'statusCategory = "To Do"'),
    ("Blocked", 'status = "Blocked"'),
])
def test_status_mapping(status: str, clause: str) -> None:
    assert build_jql_plan(_step(status=status))[0] == [f"{clause} ORDER BY updated DESC"]


@pytest.mark.parametrize(("time_range", "clause"), [
    (TimeRange.LAST_24_HOURS, "updated >= -1d"), (TimeRange.LAST_7_DAYS, "updated >= -7d"),
    (TimeRange.LAST_30_DAYS, "updated >= -30d"),
])
def test_time_range_then_without_it(time_range: TimeRange, clause: str) -> None:
    plan = build_jql_plan(_step(["login"], time_range=time_range))
    assert plan == [[f'text ~ "login" AND {clause} ORDER BY updated DESC'], ['text ~ "login" ORDER BY updated DESC']]


def test_person_uses_account_ids_or_falls_back_to_text() -> None:
    with_ids = build_jql_plan(_step(["login"], person="Priya"), account_ids=["acc-1", "acc-2"])[0][0]
    assert with_ids == ('text ~ "login" AND (assignee in ("acc-1", "acc-2") OR reporter in ("acc-1", "acc-2"))'
                        " ORDER BY updated DESC")
    assert build_jql_plan(_step(person="Priya Shah"))[0][0] == 'text ~ "\\"priya shah\\"" ORDER BY updated DESC'


def test_every_field_combined() -> None:
    jql = build_jql_plan(_step(["login"], status="done", person="Priya", time_range=TimeRange.LAST_7_DAYS),
                         account_ids=["acc-1"])[0][0]
    assert jql == ('text ~ "login" AND statusCategory = "Done" AND (assignee in ("acc-1") OR reporter in ("acc-1"))'
                   " AND updated >= -7d ORDER BY updated DESC")


def test_query_is_always_bounded() -> None:
    assert build_jql_plan(_step())[0] == ["updated >= -90d ORDER BY updated DESC"]


def test_loosening_steps() -> None:
    plan = build_jql_plan(_step(["graph", "zoom", "class"]))
    assert plan[1] == [
        'text ~ "zoom" AND text ~ "class" ORDER BY updated DESC',
        'text ~ "graph" AND text ~ "class" ORDER BY updated DESC',
        'text ~ "graph" AND text ~ "zoom" ORDER BY updated DESC',
    ]
    assert plan[2] == ['(text ~ "graph" OR text ~ "zoom" OR text ~ "class") ORDER BY updated DESC']


def test_unknown_status_can_be_searched_as_text() -> None:
    plan = build_jql_plan(_step(["login"], status="Blocked"), status_as_text=True)
    assert plan[0] == ['text ~ "login" AND text ~ "blocked" ORDER BY updated DESC']


# ---------- issue text ----------


def test_adf_to_text_and_evidence() -> None:
    adf = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "Hi "}, {"type": "mention", "attrs": {"text": "@Lee"}}]},
        {"type": "bulletList", "content": [{"type": "listItem", "content": [{"type": "paragraph", "content": [
            {"type": "text", "text": "step one"}, {"type": "hardBreak"}, {"type": "text", "text": "more"}]}]}]},
    ]}
    assert adf_to_text(adf).split() == ["Hi", "@Lee", "step", "one", "more"]
    evidence = to_evidence(_issue("PAY-12"), SITE)
    assert evidence.ref == "jira:PAY-12"
    assert evidence.title == "PAY-12: Fix login"
    assert evidence.url == "https://acme.atlassian.net/browse/PAY-12"
    assert evidence.snippet.startswith("Status: In Progress. Assignee: Priya.\nSteps")
    assert evidence.timestamp == datetime(2026, 11, 27, 10, 15, 30, 123000, tzinfo=UTC)


# ---------- search tool ----------


SEARCH = "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/search/jql"
USERS = "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/user/search"


async def test_search_requests_only_needed_fields_and_loosens(http: list[httpx.Request]) -> None:
    def search(request: httpx.Request) -> httpx.Response:
        jql = request.url.params["jql"]
        keys = ["P-1", "P-2", "P-3"] if jql.startswith('text ~ "zoom" AND text ~ "class"') else []
        return httpx.Response(200, json={"issues": [_issue(k) for k in keys]})

    _route(http, SEARCH, search)
    found = await jira.search_jira(_step(["graph", "zoom", "class"]), "tok", SITE)
    assert [e.ref for e in found] == ["jira:P-1", "jira:P-2", "jira:P-3"]
    first = http[0]
    assert first.headers["Authorization"] == "Bearer tok"
    assert first.url.params["fields"] == "summary,status,assignee,updated,description"
    assert first.url.params["maxResults"] == "10"
    assert not any(r.url.params.get("jql", "").startswith("(") for r in http)  # "any word" not needed


async def test_search_resolves_people_to_account_ids(http: list[httpx.Request]) -> None:
    _route(http, USERS, lambda r: httpx.Response(200, json=[
        {"accountId": "acc-1", "accountType": "atlassian"}, {"accountId": "app-1", "accountType": "app"}]))
    _route(http, SEARCH, lambda r: httpx.Response(200, json={"issues": [_issue("P-1")]}))
    await jira.search_jira(_step(person="Priya"), "tok", SITE)
    assert http[0].url.params["query"] == "Priya"
    assert 'assignee in ("acc-1")' in http[1].url.params["jql"]


async def test_unknown_status_falls_back_to_text(http: list[httpx.Request]) -> None:
    def search(request: httpx.Request) -> httpx.Response:
        if 'status = "Blocked"' in request.url.params["jql"]:
            return httpx.Response(400, json={"errorMessages": ["The value 'Blocked' does not exist"]})
        return httpx.Response(200, json={"issues": [_issue("P-9")]})

    _route(http, SEARCH, search)
    found = await jira.search_jira(_step(["login"], status="Blocked"), "tok", SITE)
    assert [e.ref for e in found] == ["jira:P-9"]
    assert 'text ~ "blocked"' in http[-1].url.params["jql"]


def test_issue_keys_are_found_in_keywords() -> None:
    assert jira.issue_keys(["kst-118", "KST-121, KST-125", "dashboard", "ISO-27001x", "A-0"]) == [
        "KST-118", "KST-121", "KST-125"]
    assert jira.without_keys(["KST-118", "KST-118 dashboard", "login"]) == ["dashboard", "login"]


ISSUE = "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/issue/"


async def test_issue_keys_are_read_directly(http: list[httpx.Request]) -> None:
    def issue(request: httpx.Request) -> httpx.Response:
        key = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=_issue(key)) if key == "P-7" else httpx.Response(404)

    _route(http, ISSUE, issue)
    _route(http, SEARCH, lambda r: httpx.Response(200, json={"issues": []}))
    found = await jira.search_jira(_step(["P-7"]), "tok", SITE)
    assert [e.ref for e in found] == ["jira:P-7"]
    assert [r.url.path for r in http] == ["/ex/jira/cloud-1/rest/api/3/issue/P-7"]  # no text search needed
    assert http[0].url.params["fields"] == "summary,status,assignee,updated,description"


async def test_keys_with_other_words_also_search_text(http: list[httpx.Request]) -> None:
    _route(http, ISSUE, lambda r: httpx.Response(200, json=_issue("P-7")))
    _route(http, SEARCH, lambda r: httpx.Response(200, json={"issues": [_issue("P-8"), _issue("P-7")]}))
    found = await jira.search_jira(_step(["P-7 login"]), "tok", SITE)
    assert [e.ref for e in found] == ["jira:P-7", "jira:P-8"]  # the key first, no duplicate
    assert all("p-7" not in r.url.params.get("jql", "") for r in http)


async def test_unknown_key_falls_back_to_text_search(http: list[httpx.Request]) -> None:
    _route(http, ISSUE, lambda r: httpx.Response(404))
    _route(http, SEARCH, lambda r: httpx.Response(200, json={"issues": [_issue("P-9")]}))
    found = await jira.search_jira(_step(["NOPE-1"]), "tok", SITE)
    assert [e.ref for e in found] == ["jira:P-9"]
    assert 'text ~ "nope-1"' in http[1].url.params["jql"]


async def test_401_on_a_key_is_raised(http: list[httpx.Request]) -> None:
    _route(http, ISSUE, lambda r: httpx.Response(401))
    with pytest.raises(httpx.HTTPStatusError):
        await jira.search_jira(_step(["P-7"]), "tok", SITE)


async def test_401_is_raised_so_the_caller_can_refresh(http: list[httpx.Request]) -> None:
    _route(http, SEARCH, lambda r: httpx.Response(401))
    with pytest.raises(httpx.HTTPStatusError) as raised:
        await jira.search_jira(_step(["login"]), "tok", SITE)
    assert raised.value.response.status_code == 401


# ---------- connections: tokens and sites (real dev DB, mocked Atlassian, fake Redis) ----------


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def set(self, key: str, value: str, ex: int, nx: bool = False) -> bool:
        if nx and key in self.data:
            return False
        self.data[key] = value
        return True

    async def eval(self, script: str, numkeys: int, key: str, *args: str) -> Any:
        return self.data.pop(key, None)


@pytest.fixture
def atlassian(monkeypatch: pytest.MonkeyPatch, http: list[httpx.Request]) -> list[httpx.Request]:
    settings = get_settings()
    monkeypatch.setattr(settings, "jira_client_id", "jira-client")
    monkeypatch.setattr(settings, "jira_client_secret", type(settings.database_url)("jira-secret"))
    monkeypatch.setattr(connections, "get_redis", lambda: FakeRedis())
    return http


def _resources(*sites: tuple[str, str, list[str]]) -> Handler:
    return lambda r: httpx.Response(200, json=[
        {"id": i, "url": f"https://{n}.atlassian.net", "name": n.title(), "scopes": s} for i, n, s in sites])


async def _jira_connection(user_id: uuid.UUID, *, expired: bool, status: ConnectionStatus = ConnectionStatus.ACTIVE,
                           site: bool = True) -> None:
    async with SessionLocal() as session:
        session.add(Connection(
            user_id=user_id, provider=Provider.JIRA, status=status, account_label="Acme",
            access_token_enc=encrypt("old-access"), refresh_token_enc=encrypt("old-refresh"),
            expires_at=datetime.now(UTC) + (timedelta(minutes=-5) if expired else timedelta(hours=1)),
            site_id="cloud-1" if site else None, site_url=SITE.url if site else None, site_name="Acme" if site else None,
        ))
        await session.commit()


async def _row(user_id: uuid.UUID) -> Connection:
    async with SessionLocal() as session:
        return (await session.execute(select(Connection).where(
            Connection.user_id == user_id, Connection.provider == Provider.JIRA))).scalar_one()


async def test_refresh_stores_the_rotated_refresh_token(make_user: Callable, atlassian: list[httpx.Request]) -> None:  # type: ignore[type-arg]
    user = await make_user()
    await _jira_connection(user, expired=True)
    _route(atlassian, connections.ATLASSIAN_TOKEN_URL, lambda r: httpx.Response(
        200, json={"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600}))

    assert await connections.get_valid_access_token(user, Provider.JIRA) == "new-access"
    sent = json.loads(atlassian[0].content)
    assert sent == {"grant_type": "refresh_token", "client_id": "jira-client", "client_secret": "jira-secret",
                    "refresh_token": "old-refresh"}
    row = await _row(user)
    assert decrypt(row.refresh_token_enc or "") == "new-refresh"  # the old one is now invalid at Atlassian


async def test_rejected_refresh_marks_needs_reconnect(make_user: Callable, atlassian: list[httpx.Request]) -> None:  # type: ignore[type-arg]
    user = await make_user()
    await _jira_connection(user, expired=True)
    _route(atlassian, connections.ATLASSIAN_TOKEN_URL, lambda r: httpx.Response(
        403, json={"error": "invalid_grant", "error_description": "Unknown or invalid refresh token."}))
    with pytest.raises(connections.NeedsReconnect):
        await connections.get_valid_access_token(user, Provider.JIRA)
    assert (await _row(user)).status == ConnectionStatus.NEEDS_RECONNECT


async def test_401_reuses_a_token_someone_else_just_got(make_user: Callable, atlassian: list[httpx.Request]) -> None:  # type: ignore[type-arg]
    user = await make_user()
    await _jira_connection(user, expired=False)
    # Our request failed with a token that is no longer the stored one: another request refreshed.
    token = await connections.refresh_after_unauthorized(user, Provider.JIRA, "an-older-access-token")
    assert token == "old-access"
    assert atlassian == []  # no second refresh: it would invalidate the other request's token


@pytest.mark.parametrize(("sites", "status", "site_id"), [
    ([("cloud-1", "acme", ["read:jira-work", "read:jira-user"])], ConnectionStatus.ACTIVE, "cloud-1"),
    ([("cloud-1", "acme", ["read:jira-work"]), ("cloud-2", "beta", ["read:jira-work"])], ConnectionStatus.NEEDS_SITE, None),
])
async def test_complete_picks_the_only_site_or_asks(
    make_user: Callable, atlassian: list[httpx.Request], sites: list[Any], status: ConnectionStatus, site_id: str | None,  # type: ignore[type-arg]
) -> None:
    user = await make_user()
    _route(atlassian, connections.ATLASSIAN_TOKEN_URL, lambda r: httpx.Response(200, json={
        "access_token": "a", "refresh_token": "r", "expires_in": 3600, "scope": connections.JIRA_SCOPES}))
    _route(atlassian, connections.ATLASSIAN_RESOURCES_URL, _resources(*sites))
    conn = await connections._complete_jira(user, "code")
    assert conn.status == status
    assert conn.site_id == site_id


async def test_complete_without_a_jira_site_fails(make_user: Callable, atlassian: list[httpx.Request]) -> None:  # type: ignore[type-arg]
    user = await make_user()
    _route(atlassian, connections.ATLASSIAN_TOKEN_URL, lambda r: httpx.Response(200, json={
        "access_token": "a", "refresh_token": "r", "expires_in": 3600, "scope": connections.JIRA_SCOPES}))
    _route(atlassian, connections.ATLASSIAN_RESOURCES_URL, _resources(("conf-1", "wiki", ["read:confluence-content.all"])))
    with pytest.raises(connections.ConnectFlowError) as raised:
        await connections._complete_jira(user, "code")
    assert raised.value.reason == "no_jira_site"


async def test_choosing_a_site(make_user: Callable, atlassian: list[httpx.Request]) -> None:  # type: ignore[type-arg]
    user = await make_user()
    await _jira_connection(user, expired=False, status=ConnectionStatus.NEEDS_SITE, site=False)
    _route(atlassian, connections.ATLASSIAN_RESOURCES_URL,
           _resources(("cloud-1", "acme", ["read:jira-work"]), ("cloud-2", "beta", ["read:jira-work"])))

    with pytest.raises(connections.NeedsSiteChoice):
        await connections.jira_site(user)
    with pytest.raises(connections.ConnectFlowError) as raised:
        await connections.choose_jira_site(user, "cloud-999")
    assert raised.value.reason == "unknown_site"

    conn = await connections.choose_jira_site(user, "cloud-2")
    assert (conn.status, conn.site_id, conn.site_url) == (ConnectionStatus.ACTIVE, "cloud-2", "https://beta.atlassian.net")
    assert await connections.jira_site(user) == JiraSite("cloud-2", "https://beta.atlassian.net", "Beta")


async def test_site_routes_only_touch_your_own_connection(
    client: httpx.AsyncClient, make_user: Callable, sign_in: Callable, atlassian: list[httpx.Request],  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core import ratelimit

    async def no_limit(*rules: Any) -> None:
        return None

    monkeypatch.setattr(ratelimit, "enforce", no_limit)
    owner, stranger = await make_user(), await make_user()
    await _jira_connection(owner, expired=False, status=ConnectionStatus.NEEDS_SITE, site=False)
    _route(atlassian, connections.ATLASSIAN_RESOURCES_URL, _resources(("cloud-1", "acme", ["read:jira-work"])))

    sign_in(stranger)
    assert (await client.get("/connections/jira/sites")).status_code == 404
    assert (await client.put("/connections/jira/site", json={"site_id": "cloud-1"})).status_code == 404
    assert (await _row(owner)).status == ConnectionStatus.NEEDS_SITE  # untouched

    sign_in(owner)
    sites = (await client.get("/connections/jira/sites")).json()
    assert sites == [{"id": "cloud-1", "name": "Acme", "url": "https://acme.atlassian.net"}]
    chosen = (await client.put("/connections/jira/site", json={"site_id": "cloud-1"})).json()
    assert chosen["status"] == "active"
    assert chosen["site"] == {"id": "cloud-1", "name": "Acme", "url": "https://acme.atlassian.net"}


async def test_jira_start_url(atlassian: list[httpx.Request], monkeypatch: pytest.MonkeyPatch) -> None:
    from urllib.parse import parse_qs, urlparse

    from app.services import oauth_state
    store = FakeRedis()
    monkeypatch.setattr(oauth_state, "get_redis", lambda: store)
    url = await connections.start_connect(uuid.uuid4(), Provider.JIRA)
    assert url.startswith("https://auth.atlassian.com/authorize?")
    q = parse_qs(urlparse(url).query)
    assert q["audience"] == ["api.atlassian.com"]
    assert q["scope"] == ["read:jira-work read:jira-user offline_access"]
    assert q["prompt"] == ["consent"] and q["response_type"] == ["code"]
    assert q["redirect_uri"] == [get_settings().jira_redirect_uri]
    assert len(store.data) == 1  # the state was saved
