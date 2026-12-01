"""Fixtures mode (app/tools/fixtures.py): the production guard, and the fake APIs behind the real
tool code. No network and no OpenAI calls."""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from app.agent.nodes import retrieval
from app.agent.plan import SearchStep, Source, TimeRange
from app.core.config import Settings
from app.tools import fixtures

FIXTURES = Path(__file__).resolve().parents[1] / "eval" / "fixtures"
NOW = datetime(2026, 11, 20, 17, tzinfo=UTC)


def _real_settings(**fields: Any) -> Settings:
    return Settings(**fields)  # the rest comes from backend/.env, as in get_settings()


def _settings(environment: str, directory: Path | None) -> Any:
    return SimpleNamespace(environment=environment, eval_fixtures_dir=directory)


@pytest.fixture
def fixtures_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fixtures, "get_settings", lambda: _settings("development", FIXTURES))


def _step(source: Source, keywords: list[str], **fields: Any) -> SearchStep:
    return SearchStep(
        source=source,
        keywords=keywords,
        status=fields.get("status"),
        person=fields.get("person"),
        time_range=fields.get("time_range", TimeRange.ANY),
    )


# ---------- the production guard ----------


@pytest.mark.parametrize("environment", ["production", "Production", " PROD "])
def test_settings_refuse_fixtures_in_production(environment: str) -> None:
    with pytest.raises(ValidationError, match="EVAL_FIXTURES_DIR"):
        _real_settings(environment=environment, eval_fixtures_dir=FIXTURES)


def test_settings_allow_fixtures_outside_production() -> None:
    assert _real_settings(environment="development", eval_fixtures_dir=FIXTURES).eval_fixtures_dir == FIXTURES
    assert _real_settings(environment="production", eval_fixtures_dir=None).eval_fixtures_dir is None


def test_workspace_refuses_in_production_even_if_settings_slipped_through(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fixtures, "get_settings", lambda: _settings("production", FIXTURES))
    with pytest.raises(fixtures.FixturesRefused):
        fixtures.workspace()


def test_workspace_refuses_when_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fixtures, "get_settings", lambda: _settings("development", None))
    assert not fixtures.enabled()
    assert fixtures.today() is None  # the planner keeps the real date
    with pytest.raises(fixtures.FixturesRefused):
        fixtures.workspace()


async def test_production_search_is_refused_and_reads_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fixtures, "get_settings", lambda: _settings("production", FIXTURES))
    with pytest.raises(fixtures.FixturesRefused):
        await fixtures.search(_step(Source.GMAIL, ["pen test"]))


async def test_fetch_source_in_fixtures_mode_never_touches_tokens_or_cache(
    fixtures_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("fixtures mode must not read connections, tokens or the cache")

    for name in ("get_valid_access_token", "jira_site_and_token", "refresh_after_unauthorized"):
        monkeypatch.setattr(retrieval, name, forbidden)
    monkeypatch.setattr(retrieval.search_cache, "get", forbidden)
    monkeypatch.setattr(retrieval.search_cache, "put", forbidden)

    for source, keywords in ((Source.GMAIL, ["pen test"]), (Source.NOTION, ["runbook"]), (Source.JIRA, ["security"])):
        update = await retrieval.fetch_source({"step": _step(source, keywords), "user_id": str(uuid.uuid4())})
        assert "errors" not in update
        assert update["evidence"], source
        assert all(e.ref.startswith(f"{source.value}:") for e in update["evidence"])


def test_today_is_the_frozen_fixture_date(fixtures_on: None) -> None:
    assert fixtures.today() == NOW.date()


# ---------- Gmail ----------

EMAIL = {
    "id": "x1",
    "date": "2026-11-17T10:00:00Z",
    "from": "Ken Mori <ken.mori@halden.example>",
    "to": "Dana <dana@halden.example>",
    "subject": "Load testing quote - approved",
    "body": "Approved. The purchase order is PO-7731.",
}


@pytest.mark.parametrize(
    ("query", "matches"),
    [
        ("approved", True),
        ("APPROVED quote", True),
        ('"load testing"', True),
        ('"testing load"', False),  # phrases keep their order
        ("approved budget", False),  # every word is required
        ("{budget quote}", True),  # any of
        ("{budget invoice}", False),
        ("PO-7731", True),
        ("Ken", True),  # the sender counts
        ("approve", False),  # whole words, no stemming (like Gmail)
        ("approved newer_than:7d", True),
        ("approved newer_than:1d", False),
    ],
)
def test_gmail_query_syntax(query: str, matches: bool) -> None:
    assert fixtures.gmail_matches(query, EMAIL, NOW) is matches


async def test_gmail_search_runs_the_real_tool(fixtures_on: None) -> None:
    found = await fixtures.search(_step(Source.GMAIL, ["staging credentials"]))
    refs = [e.ref for e in found]
    assert {"gmail:m18", "gmail:m19"} <= set(refs)
    m19 = next(e for e in found if e.ref == "gmail:m19")
    assert m19.title == "Staging credentials rotate on Monday"
    assert m19.author is not None and "Priya Raman" in m19.author
    assert m19.timestamp == datetime(2026, 11, 18, 11, tzinfo=UTC)


async def test_gmail_quoted_reply_is_cut_like_real_mail(fixtures_on: None) -> None:
    found = await fixtures.search(_step(Source.GMAIL, ["pilot", "beta environment"]))
    m30 = next(e for e in found if e.ref == "gmail:m30")
    assert "wrote:" not in m30.snippet


# ---------- Notion ----------


def test_notion_matches_titles_only() -> None:
    assert fixtures.notion_title_matches("launch runbook", "Kestrel launch runbook")
    assert fixtures.notion_title_matches("runbooks", "Kestrel launch runbook")  # plural stem
    assert not fixtures.notion_title_matches("rollback", "Kestrel launch runbook")  # body text
    assert fixtures.notion_title_matches("", "Kestrel launch runbook")  # an empty query lists every page


async def test_notion_search_reads_the_page(fixtures_on: None) -> None:
    found = await fixtures.search(_step(Source.NOTION, ["on-call"]))
    assert [e.ref for e in found] == ["notion:kestrel-on-call-rotation"]
    assert "Marcus Bell" in found[0].snippet


# ---------- Jira ----------

ISSUE = {
    "key": "KST-1",
    "summary": "Security: rate limit the password reset endpoint",
    "status": "In Review",
    "assignee": "Rhea Malik",
    "reporter": "Tom Asante",
    "updated": "2026-11-18T10:00:00Z",
    "description": "Launch blocker. Limit requests.",
    "comments": ["Waiting for Okta"],
}


@pytest.mark.parametrize(
    ("jql", "matches"),
    [
        ('text ~ "security"', True),
        ('text ~ "blockers"', True),  # plural stem
        ('text ~ "okta"', True),  # comments are searched
        ('text ~ "\\"launch blocker\\""', True),  # exact phrase
        ('text ~ "\\"blocker launch\\""', False),
        ('text ~ "kst-1"', False),  # text search does not cover issue keys
        ('statusCategory = "In Progress"', True),  # In Review is in the In Progress category
        ('statusCategory = "Done"', False),
        ('status = "In Review"', True),
        ('(assignee in ("acct-rhea-malik") OR reporter in ("acct-rhea-malik"))', True),
        ('(assignee in ("acct-tom-asante") OR reporter in ("acct-tom-asante"))', True),  # reporter
        ('assignee in ("acct-tom-asante")', False),
        ('(text ~ "invoice" OR text ~ "password")', True),
        ('text ~ "security" AND updated >= -7d ORDER BY updated DESC', True),
        ('text ~ "security" AND updated >= -1d ORDER BY updated DESC', False),
    ],
)
def test_jql_matching(jql: str, matches: bool) -> None:
    assert fixtures.jql_matches(jql, ISSUE, NOW) is matches


def test_unknown_status_is_a_400_like_jira() -> None:
    with pytest.raises(fixtures.JqlError):
        fixtures.jql_matches('status = "Blocked"', ISSUE, NOW)


def test_split_top_level_respects_quotes_and_parentheses() -> None:
    parts = fixtures.split_top_level('text ~ "a AND b" AND (x OR y AND z) AND c', " AND ")
    assert parts == ['text ~ "a AND b"', "(x OR y AND z)", "c"]


async def test_jira_unknown_status_falls_back_to_text_through_the_real_tool(fixtures_on: None) -> None:
    found = await fixtures.search(_step(Source.JIRA, ["security"], status="Blocked"))
    assert {e.ref for e in found} == {"jira:KST-131", "jira:KST-132", "jira:KST-134"}


async def test_jira_issue_key_is_read_through_the_real_tool(fixtures_on: None) -> None:
    found = await fixtures.search(_step(Source.JIRA, ["KST-118"]))
    assert [e.ref for e in found] == ["jira:KST-118"]
    assert (await fixtures.search(_step(Source.JIRA, ["KST-999"]))) == []  # 404, then no text match


async def test_jira_person_search_uses_account_ids(fixtures_on: None) -> None:
    found = await fixtures.search(_step(Source.JIRA, [], person="Tom"))
    refs = {e.ref for e in found}
    assert {"jira:KST-115", "jira:KST-125"} <= refs  # assigned
    assert "jira:KST-129" in refs  # reported by Tom: the real query matches reporters too
    kst125 = next(e for e in found if e.ref == "jira:KST-125")
    assert kst125.snippet.startswith("Status: In Progress. Assignee: Tom Asante.")
