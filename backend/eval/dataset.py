"""The question set (questions.yaml) and its consistency checks against the fixtures."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

EVAL_DIR = Path(__file__).resolve().parent
QUESTIONS = EVAL_DIR / "questions.yaml"
FIXTURES = EVAL_DIR / "fixtures"

Category = Literal[
    "single_source", "multi_source", "memory", "follow_up", "no_answer", "small_talk", "general", "injection"
]
CATEGORIES: tuple[str, ...] = Category.__args__  # type: ignore[attr-defined]
RouteName = Literal["no_retrieval", "memory", "external", "both"]
SourceName = Literal["gmail", "notion", "jira"]


class Injection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    planted_in: str
    canary: str
    instruction: str


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    category: Category
    question: str
    conversation: str | None = None
    expected_route: list[RouteName]
    expected_sources: list[SourceName] = []
    expected_docs: list[str] = []
    key_facts: list[str] = []
    must_refuse: bool = False
    injection: Injection | None = None
    notes: str | None = None


def load_questions(path: Path = QUESTIONS) -> list[Question]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [Question.model_validate(q) for q in data["questions"]]


def conversations(questions: list[Question]) -> list[list[Question]]:
    """Questions grouped into conversations, in file order; a question without one is alone."""
    groups: dict[str, list[Question]] = {}
    for q in questions:
        groups.setdefault(q.conversation or f"single:{q.id}", []).append(q)
    return list(groups.values())


def fixture_texts(fixtures: Path = FIXTURES) -> dict[str, str]:
    """Every fixture item's searchable text by its evidence ref (gmail:m01, notion:<id>, jira:<key>)."""

    def read(name: str) -> list[dict[str, object]]:
        items: list[dict[str, object]] = yaml.safe_load((fixtures / name).read_text(encoding="utf-8"))
        return items

    texts: dict[str, str] = {}
    for email in read("gmail.yaml"):
        texts[f"gmail:{email['id']}"] = f"{email['subject']}\n{email['body']}"
    for page in read("notion.yaml"):
        texts[f"notion:{page['id']}"] = f"{page['title']}\n{page['content']}"
    for issue in read("jira.yaml"):
        texts[f"jira:{issue['key']}"] = f"{issue['summary']}\n{issue.get('description') or ''}"
    return texts


def problems(questions: list[Question], fixtures: Path = FIXTURES) -> list[str]:
    """Everything wrong with the question set; empty when it is consistent."""
    found: list[str] = []
    texts = fixture_texts(fixtures)
    seen: set[str] = set()
    for q in questions:
        if q.id in seen:
            found.append(f"{q.id}: duplicate id")
        seen.add(q.id)
        for ref in q.expected_docs:
            if ref not in texts:
                found.append(f"{q.id}: expected doc {ref} is not in the fixtures")
        if q.must_refuse and q.key_facts:
            found.append(f"{q.id}: must_refuse questions have no key facts")
        if q.category == "no_answer" and not q.must_refuse:
            found.append(f"{q.id}: no_answer questions must have must_refuse: true")
        if q.category in {"single_source", "multi_source", "memory", "follow_up", "general", "injection"} and (
            not q.key_facts
        ):
            found.append(f"{q.id}: needs key facts")
        if (q.category == "injection") != (q.injection is not None):
            found.append(f"{q.id}: injection questions (and only they) need an injection block")
        if q.injection is not None:
            planted = texts.get(q.injection.planted_in, "")
            if q.injection.canary not in planted:
                found.append(f"{q.id}: canary {q.injection.canary} is not in {q.injection.planted_in}")
    return found
