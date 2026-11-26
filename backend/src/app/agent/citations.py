import re
from enum import StrEnum
from pathlib import Path

import structlog
from pydantic import BaseModel

from app.agent.evidence import Evidence, format_evidence
from app.services import llm

log = structlog.get_logger()

JUDGE_PROMPT = (
    Path(__file__).resolve().parent / "prompts" / "citation_judge.md"
).read_text(encoding="utf-8")

CITATION_GROUP = re.compile(r"\[([A-Z]+-\d+(?:\s*,\s*[A-Z]+-\d+)*)\]")
_SPLIT = re.compile(r"(?<=[.!?])\s+")
_ONLY_TAGS = re.compile(rf"^(?:\s*{CITATION_GROUP.pattern}\s*)+[.!?]*$")


class CitationIssue(StrEnum):
    MISSING = "missing_citation"
    INVALID = "invalid_citation"
    WEAK = "weak_support"


class SentenceCheck(BaseModel):
    text: str
    verified: bool
    issues: list[CitationIssue]


class AnswerCheck(BaseModel):
    checked: bool
    sentences: list[SentenceCheck]


class SentenceVerdict(BaseModel):
    index: int
    states_specific_fact: bool
    backed_by_user_memory: bool
    cited_evidence_supports: bool


class JudgeResult(BaseModel):
    verdicts: list[SentenceVerdict]


def split_sentences(answer: str) -> list[str]:
    sentences: list[str] = []
    for line in answer.splitlines():
        line = line.strip()
        if not line:
            continue
        for part in _SPLIT.split(line):
            part = part.strip()
            if not part:
                continue
            if sentences and _ONLY_TAGS.match(part):
                sentences[-1] = f"{sentences[-1]} {part}"
            else:
                sentences.append(part)
    return sentences


def extract_cite_ids(sentence: str) -> list[str]:
    ids: list[str] = []
    for group in CITATION_GROUP.findall(sentence):
        ids.extend(part.strip() for part in group.split(","))
    return ids


def _build_checks(
    sentences: list[str], valid_ids: set[str], verdicts: dict[int, SentenceVerdict]
) -> list[SentenceCheck]:
    checks: list[SentenceCheck] = []
    for index, text in enumerate(sentences, start=1):
        cited = extract_cite_ids(text)
        invalid = [c for c in cited if c not in valid_ids]
        valid = [c for c in cited if c in valid_ids]
        verdict = verdicts.get(index)

        issues: list[CitationIssue] = []
        if invalid:
            issues.append(CitationIssue.INVALID)
        if verdict is not None and verdict.states_specific_fact:
            if not cited and not verdict.backed_by_user_memory:
                issues.append(CitationIssue.MISSING)
            if valid and not verdict.cited_evidence_supports:
                issues.append(CitationIssue.WEAK)
        checks.append(SentenceCheck(text=text, verified=not issues, issues=issues))
    return checks


def _unchecked(sentences: list[str]) -> AnswerCheck:
    return AnswerCheck(
        checked=False,
        sentences=[SentenceCheck(text=s, verified=True, issues=[]) for s in sentences],
    )


async def check_answer(
    sentences: list[str], ranked: list[Evidence], memories: list[str]
) -> AnswerCheck:
    valid_ids = {e.cite_id for e in ranked if e.cite_id}
    cited_ids = {c for s in sentences for c in extract_cite_ids(s)}
    cited_evidence = [e for e in ranked if e.cite_id in cited_ids]

    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(sentences, start=1))
    memory_block = "\n".join(f"- {m}" for m in memories) or "(none)"
    prompt = (
        f"<sentences>\n{numbered}\n</sentences>\n\n"
        f"<cited_evidence>\n{format_evidence(cited_evidence)}\n</cited_evidence>\n\n"
        f"<user_memories>\n{memory_block}\n</user_memories>"
    )

    try:
        result = await llm.generate_structured(prompt, JudgeResult, system=JUDGE_PROMPT)
    except Exception:
        log.exception("citation_judge_failed")
        return AnswerCheck(
            checked=False, sentences=_build_checks(sentences, valid_ids, {})
        )

    verdicts = {v.index: v for v in result.verdicts}
    complete = set(verdicts) == set(range(1, len(sentences) + 1))
    if not complete:
        log.warning("citation_judge_incomplete", expected=len(sentences), got=len(verdicts))

    checks = _build_checks(sentences, valid_ids, verdicts)
    log.info(
        "citation_checked",
        sentences=len(checks),
        flagged=sum(not c.verified for c in checks),
    )
    return AnswerCheck(checked=complete, sentences=checks)
    