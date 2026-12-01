"""The two-stage citation check: instant marks in code, then the follow-up (embeddings first,
the LLM judge only for borderline sentences)."""

from typing import Any

import pytest

from app.agent import citations
from app.agent.citations import (
    AnswerCheck,
    CitationIssue,
    JudgeResult,
    SentenceVerdict,
    details_found,
    extract_cite_ids,
    final_check,
    looks_factual,
    quick_check,
    split_sentences,
)
from app.agent.evidence import Evidence
from app.agent.plan import Source
from app.core.config import get_settings
from app.services import llm

MISSING, INVALID, WEAK = CitationIssue.MISSING, CitationIssue.INVALID, CitationIssue.WEAK

LAUNCH = Evidence(ref="gmail:1", source=Source.GMAIL, title="Project X launch moved",
                  snippet="We moved the Project X launch to Friday, March 14.", url="https://mail.google.com/1",
                  author="sam@example.com", timestamp=None, cite_id="GMAIL-1")
TICKET = Evidence(ref="jira:1", source=Source.JIRA, title="PAY-212 Checkout fails",
                  snippet="Status: In Progress. Assignee: Priya.", url="https://x.atlassian.net/1",
                  author=None, timestamp=None, cite_id="JIRA-1")


def _issues(check: AnswerCheck) -> list[list[CitationIssue]]:
    return [s.issues for s in check.sentences]


# ---------- stage 1: in code ----------


def test_citation_ids_not_in_the_evidence_are_invalid() -> None:
    check = quick_check(["The launch is on Friday [GMAIL-1].", "It moved twice [GMAIL-7]."], [LAUNCH], [])
    assert _issues(check) == [[], [INVALID]]


def test_uncited_specific_facts_are_missing_a_citation() -> None:
    sentences = [
        "The launch is on Friday, March 14.",  # a date, no citation
        "Here is what I found.",  # nothing specific
        "I could not find any emails about the 2025 budget.",  # about the search itself
        "Priya owns the ticket [JIRA-1].",
    ]
    check = quick_check(sentences, [LAUNCH, TICKET], [])
    assert _issues(check) == [[MISSING], [], [], []]
    assert check.pending and not check.checked  # the cited sentence still goes to the follow-up


def test_nothing_is_missing_when_there_was_no_evidence_to_cite() -> None:
    check = quick_check(["Your launch is on Friday, March 14."], [], [])
    assert _issues(check) == [[]]
    assert not check.pending and check.checked


def test_with_memories_uncited_facts_wait_for_the_follow_up() -> None:
    # Memories are never cited: the follow-up decides, so no mark appears and then vanishes.
    check = quick_check(["You joined on March 3."], [LAUNCH], ["[role] User joined Acme on March 3"])
    assert _issues(check) == [[]]
    assert check.pending


def test_a_tag_after_the_full_stop_belongs_to_the_sentence_before() -> None:
    answer = "The quote was $12,000. [GMAIL-1] He approved it [GMAIL-2]. [JIRA-1]\n[GMAIL-3] A new line."
    assert split_sentences(answer) == [
        "The quote was $12,000. [GMAIL-1]",
        "He approved it [GMAIL-2]. [JIRA-1]",
        "[GMAIL-3] A new line.",  # a line that starts with a tag keeps it
    ]
    check = quick_check(split_sentences(answer), [LAUNCH], [])
    assert MISSING not in _issues(check)[0]  # the $12,000 sentence is cited
    # Glued to the full stop: still split, and the tag stays with its sentence.
    assert split_sentences("It is at 14:00 CET.[GMAIL-1] In Lisbon, that is 13:00.") == [
        "It is at 14:00 CET. [GMAIL-1]", "In Lisbon, that is 13:00."]
    assert split_sentences("Version 2.[GMAIL-1]") == ["Version 2. [GMAIL-1]"]


def test_markdown_link_text_is_not_a_citation() -> None:
    sentence = "See [KST-131](https://x.atlassian.net/browse/KST-131) for details [JIRA-1]."
    assert extract_cite_ids(sentence) == ["JIRA-1"]
    assert _issues(quick_check([sentence], [TICKET], [])) == [[]]


@pytest.mark.parametrize(
    ("sentence", "factual"),
    [
        ("The invoice is $8,450.", True), ("Reply to sam@example.com.", True), ("It happens tomorrow.", True),
        ("The review is in January.", True), ("Here is a summary.", False),
        ("I couldn't find tickets about PAY-9.", False), ("No emails match 2024.", False),
    ],
)
def test_looks_factual(sentence: str, factual: bool) -> None:
    assert looks_factual(sentence) is factual


def test_details_must_appear_in_the_cited_text() -> None:
    evidence = ["Budget review on Jan 20. Launch Friday, March 14th. Total $8,450.00."]
    assert details_found("The budget review is on January 20 [GMAIL-1].", evidence)
    assert details_found("The launch is on Fri, March 14 [GMAIL-1].", evidence)
    assert details_found("The total is $8,450.00 [GMAIL-1].", evidence)
    assert not details_found("The launch is on Monday, March 14 [GMAIL-1].", evidence)
    assert not details_found("The total is $4,850.00 [GMAIL-1].", evidence)
    assert details_found("The citation id's number is not a detail [GMAIL-9].", evidence)


# ---------- stage 2: the follow-up ----------


class FakeCheckModels:
    """Embeddings: each sentence gets a vector chosen by the test (the evidence vector is
    [1, 0], so a sentence's first coordinate is its similarity). The judge records the
    sentences it was asked about and answers from `supports` / `from_memory`."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.vectors: dict[str, list[float]] = {}
        self.judged: list[str] = []
        self.supports = False
        self.from_memory = False
        self.fail = False
        monkeypatch.setattr(citations, "embed_many", self.embed_many)
        monkeypatch.setattr(llm, "generate_structured", self.judge)

    async def embed_many(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        return [self.vectors.get(t, [0.0, 1.0]) for t in texts]

    async def judge(self, prompt: str, schema: type[Any], system: str | None = None) -> Any:
        assert schema is JudgeResult
        if self.fail:
            raise llm.LLMOutputError("refused")
        block = prompt.split("<sentences>\n")[1].split("\n</sentences>")[0]
        lines = block.splitlines()
        self.judged.extend(line.split(". ", 1)[1] for line in lines)
        return JudgeResult(verdicts=[
            SentenceVerdict(index=i, states_specific_fact=True, backed_by_user_memory=self.from_memory,
                            cited_evidence_supports=self.supports)
            for i in range(1, len(lines) + 1)
        ])


@pytest.fixture
def models(monkeypatch: pytest.MonkeyPatch) -> FakeCheckModels:
    return FakeCheckModels(monkeypatch)


VECTORS = {"GMAIL-1": [1.0, 0.0]}


def _vec(similarity: float) -> list[float]:
    return [similarity, (1 - similarity**2) ** 0.5]


async def _final(sentences: list[str], memories: list[str] | None = None) -> AnswerCheck:
    memories = memories or []
    return await final_check(quick_check(sentences, [LAUNCH], memories), [LAUNCH], memories, VECTORS)


async def test_clearly_supported_sentence_needs_no_judge(models: FakeCheckModels) -> None:
    models.vectors = {"The launch moved to Friday, March 14.": _vec(0.8)}
    check = await _final(["The launch moved to Friday, March 14 [GMAIL-1]."])
    assert _issues(check) == [[]] and check.checked and not check.pending
    assert models.judged == []


async def test_by_default_a_low_score_alone_never_marks_a_sentence_weak(models: FakeCheckModels) -> None:
    # Real supported sentences scored as low as 0.26: only the judge may call them weak.
    models.vectors = {"Lee owns hiring.": _vec(0.1)}
    models.supports = True
    check = await _final(["Lee owns hiring [GMAIL-1]."])
    assert models.judged == ["Lee owns hiring [GMAIL-1]."]
    assert _issues(check) == [[]]


async def test_with_a_low_threshold_an_unrelated_citation_is_weak_without_the_judge(
    models: FakeCheckModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "citation_support_low", 0.3)
    models.vectors = {"Lee owns hiring.": _vec(0.1)}
    check = await _final(["Lee owns hiring [GMAIL-1]."])
    assert _issues(check) == [[WEAK]] and check.checked
    assert models.judged == []


async def test_only_borderline_sentences_go_to_the_judge(models: FakeCheckModels) -> None:
    models.vectors = {
        "The launch moved to Friday, March 14.": _vec(0.8),  # supported
        "Marketing launches the same day.": _vec(0.5),  # borderline
    }
    check = await _final(["The launch moved to Friday, March 14 [GMAIL-1].", "Marketing launches the same day [GMAIL-1]."])
    assert models.judged == ["Marketing launches the same day [GMAIL-1]."]
    assert _issues(check) == [[], [WEAK]]  # the judge said it is not supported


async def test_a_wrong_date_goes_to_the_judge_even_when_similar(models: FakeCheckModels) -> None:
    models.vectors = {"The launch moved to Monday, March 14.": _vec(0.85)}
    models.supports = False
    check = await _final(["The launch moved to Monday, March 14 [GMAIL-1]."])
    assert models.judged == ["The launch moved to Monday, March 14 [GMAIL-1]."]
    assert _issues(check) == [[WEAK]]


async def test_uncited_fact_from_memory_is_cleared_or_judged(models: FakeCheckModels) -> None:
    memory = "[role] User joined Acme on March 3"
    models.vectors = {"You joined Acme on March 3.": [1.0, 0.0], memory: [1.0, 0.0]}
    check = await _final(["You joined Acme on March 3."], [memory])
    assert _issues(check) == [[]] and models.judged == []

    models.vectors = {"Your manager is Dana since May 1.": [0.0, 1.0], memory: [1.0, 0.0]}
    models.from_memory = False
    check = await _final(["Your manager is Dana since May 1."], [memory])
    assert models.judged == ["Your manager is Dana since May 1."]
    assert _issues(check) == [[MISSING]]


async def test_failed_judge_leaves_the_answer_unchecked(models: FakeCheckModels) -> None:
    models.vectors = {"Marketing launches the same day.": _vec(0.5)}
    models.fail = True
    check = await _final(["Marketing launches the same day [GMAIL-1]."])
    assert not check.checked and not check.pending
    assert _issues(check) == [[]]
