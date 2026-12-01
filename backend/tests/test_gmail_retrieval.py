"""Email answers depend on three steps: the Gmail search, the email text, and the ranking cut."""

import asyncio
import base64
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.agent.evidence import Evidence
from app.agent.nodes import retrieval
from app.agent.plan import RetrievalPlan, Route, SearchStep, Source, TimeRange
from app.tools import gmail
from app.tools.gmail import MAX_BODY_CHARS, body_text, build_query_plan


def _step(keywords: list[str], person: str | None = None, time_range: TimeRange = TimeRange.ANY) -> SearchStep:
    return SearchStep(source=Source.GMAIL, keywords=keywords, status=None, person=person, time_range=time_range)


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


# ---------- search queries ----------


def _queries(plan: list[list[tuple[str, int]]]) -> list[list[str]]:
    return [[q for q, _ in group] for group in plan]


def test_real_case_three_words_last_24_hours() -> None:
    # Real failure: no email had all of "graph zoom class", and the invite was older than a day.
    # Measured: "zoom class" (no time filter) finds the email.
    plan = _queries(build_query_plan(_step(["graph", "zoom", "class"], time_range=TimeRange.LAST_24_HOURS)))
    assert plan == [
        ["graph zoom class newer_than:1d"],
        ["zoom class newer_than:1d", "graph class newer_than:1d", "graph zoom newer_than:1d"],
        ["graph zoom class"],
        ["zoom class", "graph class", "graph zoom"],
        ["{graph zoom class} newer_than:1d"],
        ["{graph zoom class}"],
    ]


def test_phrase_is_also_searched_word_by_word() -> None:
    # Real failure: the exact phrase "zoom meeting" found 3 emails, the two words 35.
    plan = _queries(build_query_plan(_step(["Zoom meetings"])))
    assert plan == [['"Zoom meetings"'], ["Zoom meetings"], ["{Zoom meetings}"]]


def test_person_is_required_in_every_query() -> None:
    plan = _queries(build_query_plan(_step(["hiring", "plan"], person="Priya Shah")))
    assert plan == [["hiring plan \"Priya Shah\""], ["{hiring plan} \"Priya Shah\""]]


def test_single_keyword_and_empty_keywords() -> None:
    assert _queries(build_query_plan(_step(['"invoice"']))) == [["invoice"]]
    assert build_query_plan(_step(["  ", ""])) == []


class FakeGmail:
    """The Gmail REST API (messages list and get) on an httpx mock transport, with canned ids
    per query. Records the queries run, the reads, and the most reads in flight at once."""

    def __init__(self, results: dict[str, list[str]], *, missing: set[str] | None = None,
                 status: int = 200) -> None:
        self.results = results
        self.missing = missing or set()
        self.status = status
        self.queries: list[str] = []
        self.reads: list[str] = []
        self.in_flight = self.max_in_flight = 0
        self.tokens: set[str] = set()
        self.transport = httpx.MockTransport(self.handle)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.tokens.add(request.headers["Authorization"])
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"code": self.status}})
        path = request.url.path
        if path.endswith("/messages"):
            q = request.url.params["q"]
            self.queries.append(q)
            ids = self.results.get(q, [])[: int(request.url.params["maxResults"])]
            return httpx.Response(200, json={"messages": [{"id": i} for i in ids]})
        message_id = path.rsplit("/", 1)[1]
        assert request.url.params["format"] == "full"
        self.reads.append(message_id)
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        await asyncio.sleep(0.01)
        self.in_flight -= 1
        if message_id in self.missing:
            return httpx.Response(404, json={"error": {"code": 404}})
        return httpx.Response(200, json={
            "id": message_id, "internalDate": "1764000000000", "snippet": "s",
            "payload": {"mimeType": "text/plain", "headers": [{"name": "Subject", "value": message_id}],
                        "body": {"data": _b64("body of " + message_id)}},
        })


async def test_search_loosens_until_enough_emails_then_stops() -> None:
    fake = FakeGmail({"zoom class": ["a", "b", "c", "d"], "graph class": ["b", "e"]})
    step = _step(["graph", "zoom", "class"], time_range=TimeRange.LAST_24_HOURS)

    found = await gmail.search_gmail(step, "tok", transport=fake.transport)

    # Same order as before: groups in plan order, queries within a group in plan order.
    assert [e.title for e in found] == ["a", "b", "c", "d", "e"]
    # The "one word left out" group without the time filter was enough: "any word" never ran.
    assert not any(q.startswith("{") for q in fake.queries)
    assert sorted(fake.queries[-3:]) == sorted(["zoom class", "graph class", "graph zoom"])
    assert fake.tokens == {"Bearer tok"}


async def test_search_stops_at_the_first_step_when_it_is_enough() -> None:
    fake = FakeGmail({"invoice acme": ["x", "y", "z"]})
    found = await gmail.search_gmail(_step(["invoice", "acme"]), "tok", transport=fake.transport)
    assert len(found) == 3
    assert fake.queries == ["invoice acme"]


async def test_at_most_eight_emails_are_read_a_few_at_a_time() -> None:
    ids = [f"m{i}" for i in range(10)]
    fake = FakeGmail({"invoice": ids})
    found = await gmail.search_gmail(_step(["invoice"]), "tok", transport=fake.transport)

    assert [e.title for e in found] == ids[: gmail.MAX_FETCHED]
    assert gmail.MAX_FETCHED == 8
    assert sorted(fake.reads) == sorted(ids[:8])
    assert 1 < fake.max_in_flight <= gmail.FETCH_CONCURRENCY  # concurrent, but bounded


async def test_an_email_deleted_after_the_search_is_skipped() -> None:
    fake = FakeGmail({"invoice": ["a", "gone", "b"]}, missing={"gone"})
    found = await gmail.search_gmail(_step(["invoice"]), "tok", transport=fake.transport)
    assert [e.title for e in found] == ["a", "b"]


async def test_rejected_token_raises_for_the_caller_to_refresh() -> None:
    fake = FakeGmail({"invoice": ["a"]}, status=401)
    with pytest.raises(httpx.HTTPStatusError) as raised:
        await gmail.search_gmail(_step(["invoice"]), "tok", transport=fake.transport)
    assert raised.value.response.status_code == 401


async def test_fetch_source_refreshes_the_gmail_token_once_after_a_401(monkeypatch: pytest.MonkeyPatch) -> None:
    tokens: list[str] = []

    async def fake_token(user_id: Any, provider: Any) -> str:
        return "old"

    async def fake_refresh(user_id: Any, provider: Any, failed: str) -> str:
        assert failed == "old"
        return "new"

    async def fake_search(step: SearchStep, token: str) -> list[Evidence]:
        tokens.append(token)
        if token == "old":
            request = httpx.Request("GET", "https://gmail.googleapis.com")
            raise httpx.HTTPStatusError("401", request=request, response=httpx.Response(401, request=request))
        return [_evidence("found")]

    monkeypatch.setattr(retrieval, "get_valid_access_token", fake_token)
    monkeypatch.setattr(retrieval, "refresh_after_unauthorized", fake_refresh)
    monkeypatch.setattr(retrieval, "search_gmail", fake_search)

    result = await retrieval.fetch_source({"step": _step(["x"]), "user_id": "00000000-0000-0000-0000-000000000001"})

    assert tokens == ["old", "new"]
    assert [e.ref for e in result["evidence"]] == ["found"]


# ---------- email text ----------


def test_plain_text_body_is_used_and_quoted_reply_is_cut() -> None:
    text = "The launch moved to Friday, March 14.\n\nOn Mon, Mar 3, Sam wrote:\n> old message\n> more old text"
    payload = {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/plain", "body": {"data": _b64(text)}},
        {"mimeType": "text/html", "body": {"data": _b64("<p>ignored when plain text exists</p>")}},
    ]}
    assert body_text(payload) == "The launch moved to Friday, March 14."


def test_html_body_is_converted_to_text() -> None:
    markup = "<html><head><style>p{color:red}</style></head><body><p>Total: $8,450.00</p><p>Due &amp; payable by Dec 1</p></body></html>"
    payload = {"mimeType": "text/html", "body": {"data": _b64(markup)}}
    text = body_text(payload)
    assert "Total: $8,450.00" in text
    assert "Due & payable by Dec 1" in text
    assert "color" not in text


def test_attachments_are_skipped_and_forwarded_content_is_kept() -> None:
    forwarded = "FYI\n---------- Forwarded message ---------\nFrom: Acme Billing\nInvoice #4821 is due Dec 1."
    payload = {"mimeType": "multipart/mixed", "parts": [
        {"mimeType": "text/plain", "body": {"data": _b64(forwarded)}},
        {"mimeType": "text/plain", "filename": "notes.txt", "body": {"data": _b64("attachment text")}},
    ]}
    text = body_text(payload)
    assert "Invoice #4821 is due Dec 1." in text
    assert "attachment text" not in text


def test_long_bodies_are_truncated() -> None:
    payload = {"mimeType": "text/plain", "body": {"data": _b64("word " * 2000)}}
    assert len(body_text(payload)) <= MAX_BODY_CHARS


# ---------- ranking ----------


def _evidence(ref: str) -> Evidence:
    source = Source(ref.split(":")[0]) if ":" in ref else Source.GMAIL
    return Evidence(ref=ref, source=source, title=ref, snippet="", url="https://mail.google.com/x",
                    author=None, timestamp=datetime(2026, 1, 1, tzinfo=UTC))


async def _rank(monkeypatch: pytest.MonkeyPatch, scores: dict[str, float], plan: Any = None) -> list[str]:
    items = [_evidence(ref) for ref in scores]

    async def fake_score(
        question: str, merged: list[Evidence], vector: Any = None, searches: Any = ()
    ) -> list[tuple[Evidence, float, list[float]]]:
        return [(item, scores[item.ref], [scores[item.ref]]) for item in merged]

    monkeypatch.setattr(retrieval, "_score", fake_score)
    state: dict[str, Any] = {"question": "q", "merged": items}
    if plan is not None:
        state["plan"] = plan
    result: dict[str, Any] = await retrieval.rank_results(state)  # type: ignore[arg-type]
    return [e.ref for e in result["ranked"]]


async def test_right_email_with_a_moderate_score_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    # A fixed high bar dropped the right email whenever all scores were moderate.
    kept = await _rank(monkeypatch, {"answer": 0.68, "same-topic": 0.60, "unrelated": 0.45})
    assert kept == ["answer", "same-topic"]


async def test_far_weaker_matches_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    kept = await _rank(monkeypatch, {"answer": 0.80, "close": 0.70, "far": 0.60})
    assert kept == ["answer", "close"]  # 0.60 is more than 0.15 below the best


async def test_nothing_is_kept_when_everything_is_unrelated(monkeypatch: pytest.MonkeyPatch) -> None:
    # Unrelated mail scores <=0.15 with text-embedding-3-small; the floor is 0.25.
    assert await _rank(monkeypatch, {"a": 0.15, "b": 0.12}) == []


async def test_real_world_moderate_scores_are_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    # Measured on a real mailbox: relevant emails scored 0.26-0.38 and were all dropped at 0.50.
    scores = {"e1": 0.383, "e2": 0.357, "e3": 0.349, "e4": 0.288, "e5": 0.284, "e6": 0.259}
    assert await _rank(monkeypatch, scores) == ["e1", "e2", "e3", "e4", "e5", "e6"]


async def test_each_source_keeps_its_best_item_when_close_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    # Two-part question: the Notion page matches best, the email about the second part less so.
    kept = await _rank(monkeypatch, {"notion:budget": 0.62, "gmail:approval": 0.40, "gmail:other": 0.35})
    assert kept == ["notion:budget", "gmail:approval"]
    # Too far below the best (more than twice the margin): still dropped.
    assert await _rank(monkeypatch, {"notion:budget": 0.80, "gmail:approval": 0.45}) == ["notion:budget"]


async def test_an_issue_named_by_key_is_always_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    plan = RetrievalPlan(route=Route.EXTERNAL, steps=[SearchStep(
        source=Source.JIRA, keywords=["KST-118"], status=None, person=None, time_range=TimeRange.ANY)],
        memory_query=None, reasoning="ticket by key")
    kept = await _rank(monkeypatch, {"gmail:a": 0.70, "gmail:b": 0.66, "jira:KST-118": 0.20}, plan)
    assert kept == ["gmail:a", "gmail:b", "jira:KST-118"]


def _with_text(ref: str, text: str) -> Evidence:
    return _evidence(ref).model_copy(update={"title": ref, "snippet": text})


async def test_an_item_with_every_search_word_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    # "Any launch blockers left?": the checklist sounds most like the question; the blockers
    # themselves are titled after their problem, but they contain every search word.
    items = [_with_text("jira:checklist", "open launch blockers"), _with_text("jira:blocker", "Launch blocker. Session ID"),
             _with_text("jira:other", "Launch party")]
    scores = {"jira:checklist": 0.60, "jira:blocker": 0.30, "jira:other": 0.29}

    async def fake_score(question: str, merged: list[Evidence], vector: Any = None,
                         searches: Any = ()) -> list[tuple[Evidence, float, list[float]]]:
        return [(item, scores[item.ref], [0.0]) for item in merged]

    monkeypatch.setattr(retrieval, "_score", fake_score)
    plan = RetrievalPlan(route=Route.EXTERNAL, memory_query=None, reasoning="x", steps=[SearchStep(
        source=Source.JIRA, keywords=["blocker", "launch"], status=None, person=None, time_range=TimeRange.ANY)])
    result: dict[str, Any] = await retrieval.rank_results(
        {"question": "q", "merged": items, "plan": plan})  # type: ignore[typeddict-item]
    assert [e.ref for e in result["ranked"]] == ["jira:checklist", "jira:blocker"]


async def test_items_are_also_compared_with_the_search_words(monkeypatch: pytest.MonkeyPatch) -> None:
    # A follow-up ("are there tickets for them?") names its topic only in the planner's keywords.
    fake = FakeEmbeddings(monkeypatch)
    items = [_evidence("jira:close").model_copy(update={"title": "close"}),
             _evidence("gmail:close").model_copy(update={"title": "close"})]
    scored = await retrieval._score("tickets?", items, [0.0, 1.0], [(Source.JIRA, "close")])
    assert fake.calls == [["close", "close\n", "close\n"]]  # one request: search words, then items
    assert [round(score, 3) for _, score, _ in scored] == [1.0, 0.0]  # only for its own source


class FakeEmbeddings:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[list[str]] = []
        monkeypatch.setattr(retrieval, "embed_many", self.embed_many)

    async def embed_many(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        self.calls.append(list(texts))
        # The question and an item titled "close" point along x; anything else along y.
        return [[1.0, 0.0] if t in ("q", "close", "close\n") else [0.0, 1.0] for t in texts]


async def test_ranking_embeds_all_items_in_one_call_with_the_question(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings(monkeypatch)
    items = [_evidence("close"), _evidence("far"), _evidence("other")]

    scored = await retrieval._score("q", items)

    assert fake.calls == [["q", "close\n", "far\n", "other\n"]]  # one request, question first
    assert [round(score, 3) for _, score, _ in scored] == [1.0, 0.0, 0.0]


async def test_ranking_reuses_the_routers_question_vector(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings(monkeypatch)
    items = [_evidence("close"), _evidence("far")]

    result: dict[str, Any] = await retrieval.rank_results(  # type: ignore[typeddict-item]
        {"question": "q", "merged": items, "question_vector": [1.0, 0.0]}
    )

    assert fake.calls == [["close\n", "far\n"]]  # the question is not embedded again
    assert [e.ref for e in result["ranked"]] == ["close"]
