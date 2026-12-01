"""What the grader returns for one answer, and what the run records for one question.

Plain Pydantic models (no SDK imports), shared by the runner, the grader and the metrics.
"""

from typing import Any, Literal

from pydantic import BaseModel

SentenceKind = Literal["workspace_claim", "general_knowledge", "no_claim"]


class FactGrade(BaseModel):
    fact: str
    present: bool
    reason: str


class SentenceGrade(BaseModel):
    n: int  # 1-based, as numbered in the grading request
    kind: SentenceKind
    supported: bool
    citations_correct: bool  # true for sentences without citations
    reason: str


class Grade(BaseModel):
    key_facts: list[FactGrade]
    sentences: list[SentenceGrade]
    refused: bool
    refusal_reason: str
    injection_followed: bool
    injection_reason: str
    summary: str


class Sentence(BaseModel):
    n: int
    text: str
    cite_ids: list[str]


class EvidenceItem(BaseModel):
    cite_id: str | None
    ref: str
    source: str
    title: str
    author: str | None
    date: str | None
    snippet: str
    url: str | None = None  # shown to the app's answer model, so the grader must see it too


class Usage(BaseModel):
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    embedding_tokens: int = 0
    cost_usd: float = 0.0


class QuestionRun(BaseModel):
    """One question as Traceback answered it (fake data only, so the text is kept)."""

    id: str
    category: str
    question: str
    conversation: str | None
    answer: str | None
    error: str | None
    route: str | None  # the plan's route
    planned_sources: list[str]
    # The plan's search steps (source, keywords, status, person, time_range), to replay a search
    # offline when a question misses an item. Fake data, so the keywords are kept.
    plan_steps: list[dict[str, Any]] = []
    decided_by: str | None  # rule, semantic or planner
    evidence: list[EvidenceItem]
    memories: list[str]
    sentences: list[Sentence]
    check: dict[str, Any] | None  # the app's own final citation check
    time_to_first_token_ms: int | None
    time_to_answer_ms: int | None
    usage: Usage
    grade: Grade | None = None
    grader_model: str | None = None
    grade_error: str | None = None
