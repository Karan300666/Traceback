"""Email answers depend on three steps: the Gmail search, the email text, and the ranking cut."""

import base64
from datetime import UTC, datetime
from typing import Any

import pytest

from app.agent.evidence import Evidence
from app.agent.nodes import retrieval
from app.agent.plan import SearchStep, Source, TimeRange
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
    """messages().list/get, with canned ids per query; records the queries run."""

    def __init__(self, results: dict[str, list[str]]) -> None:
        self.results = results
        self.queries: list[str] = []

    def users(self) -> "FakeGmail":
        return self

    def messages(self) -> "FakeGmail":
        return self

    def list(self, userId: str, q: str, maxResults: int) -> Any:
        self.queries.append(q)
        ids = self.results.get(q, [])[:maxResults]
        return type("Req", (), {"execute": lambda _self: {"messages": [{"id": i} for i in ids]}})()

    def get(self, userId: str, id: str, format: str) -> Any:
        message = {"id": id, "internalDate": "1764000000000", "snippet": "s",
                   "payload": {"mimeType": "text/plain", "headers": [{"name": "Subject", "value": id}],
                               "body": {"data": _b64("body of " + id)}}}
        return type("Req", (), {"execute": lambda _self: message})()


def test_search_loosens_until_enough_emails_then_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeGmail({"zoom class": ["a", "b", "c", "d"], "graph class": ["b", "e"]})
    monkeypatch.setattr(gmail, "build", lambda *args, **kwargs: fake)
    step = _step(["graph", "zoom", "class"], time_range=TimeRange.LAST_24_HOURS)

    found = gmail._search_sync(object(), build_query_plan(step))  # type: ignore[arg-type]

    assert [e.title for e in found] == ["a", "b", "c", "d", "e"]
    # The "one word left out" group without the time filter was enough: "any word" never ran.
    assert not any(q.startswith("{") for q in fake.queries)
    assert fake.queries[-3:] == ["zoom class", "graph class", "graph zoom"]


def test_search_stops_at_the_first_step_when_it_is_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeGmail({"invoice acme": ["x", "y", "z"]})
    monkeypatch.setattr(gmail, "build", lambda *args, **kwargs: fake)
    found = gmail._search_sync(object(), build_query_plan(_step(["invoice", "acme"])))  # type: ignore[arg-type]
    assert len(found) == 3
    assert fake.queries == ["invoice acme"]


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
    return Evidence(ref=ref, source=Source.GMAIL, title=ref, snippet="", url="https://mail.google.com/x",
                    author=None, timestamp=datetime(2026, 1, 1, tzinfo=UTC))


async def _rank(monkeypatch: pytest.MonkeyPatch, scores: dict[str, float]) -> list[str]:
    items = [_evidence(ref) for ref in scores]

    async def fake_score(question: str, merged: list[Evidence], vector: Any = None) -> list[tuple[Evidence, float]]:
        return [(item, scores[item.ref]) for item in merged]

    monkeypatch.setattr(retrieval, "_score", fake_score)
    result: dict[str, Any] = await retrieval.rank_results({"question": "q", "merged": items})  # type: ignore[typeddict-item]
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


class FakeEmbeddings:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[list[str]] = []
        monkeypatch.setattr(retrieval, "embed_many", self.embed_many)

    async def embed_many(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        self.calls.append(list(texts))
        # The question and an item titled "close" point along x; anything else along y.
        return [[1.0, 0.0] if t in ("q", "close\n") else [0.0, 1.0] for t in texts]


async def test_ranking_embeds_all_items_in_one_call_with_the_question(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings(monkeypatch)
    items = [_evidence("close"), _evidence("far"), _evidence("other")]

    scored = await retrieval._score("q", items)

    assert fake.calls == [["q", "close\n", "far\n", "other\n"]]  # one request, question first
    assert [round(score, 3) for _, score in scored] == [1.0, 0.0, 0.0]


async def test_ranking_reuses_the_routers_question_vector(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings(monkeypatch)
    items = [_evidence("close"), _evidence("far")]

    result: dict[str, Any] = await retrieval.rank_results(  # type: ignore[typeddict-item]
        {"question": "q", "merged": items, "question_vector": [1.0, 0.0]}
    )

    assert fake.calls == [["close\n", "far\n"]]  # the question is not embedded again
    assert [e.ref for e in result["ranked"]] == ["close"]
