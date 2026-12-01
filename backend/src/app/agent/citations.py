"""Checking an answer's citations, in two stages.

1. quick_check (code only, sent with the answer): citation ids that are not in the evidence,
   and specific facts (numbers, dates, ...) stated without any citation.
2. final_check (after the answer is shown, sent as check_update): whether the cited evidence
   supports each cited sentence. Embedding similarity decides the clear cases; every number
   and date in the sentence must also appear in the cited text (similarity cannot tell
   "Friday" from "Monday"); only borderline sentences go to the LLM judge. Uncited facts are
   also cleared here when they come from the user's memories (which are never cited).
"""

import math
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import structlog
from pydantic import BaseModel

from app.agent.evidence import Evidence, format_evidence
from app.core.config import get_settings
from app.services import llm
from app.services.embeddings import embed_many

log = structlog.get_logger()

JUDGE_PROMPT = (
    Path(__file__).resolve().parent / "prompts" / "citation_judge.md"
).read_text(encoding="utf-8")

# "[GMAIL-1]" or "[GMAIL-1, JIRA-2]", but not the text of a Markdown link ("[KST-131](https://...)").
# Keep in sync with frontend/src/components/chat/sentence-view.tsx and lib/chat/convert.ts.
CITATION_GROUP = re.compile(r"\[([A-Z]+-\d+(?:\s*,\s*[A-Z]+-\d+)*)\](?!\()")
_SPLIT = re.compile(r"(?<=[.!?])\s+")
_ONLY_TAGS = re.compile(rf"^(?:\s*{CITATION_GROUP.pattern}\s*)+[.!?]*$")
# Tags that open a part: written after the previous sentence's full stop ("... $12,000. [GMAIL-1] He ...").
_LEADING_TAGS = re.compile(rf"^((?:\s*{CITATION_GROUP.pattern})+)\s*")
# A tag glued to the full stop ("2026.[GMAIL-1] In Lisbon ..."): a space lets the split see it.
_GLUED_TAG = re.compile(rf"([.!?])(?={CITATION_GROUP.pattern})")

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
           "october", "november", "december"]
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
# Full and short names map to one form, so "Jan 20" in the evidence matches "January 20".
_NAME_FORMS = {
    **{m: m[:3] for m in _MONTHS}, **{m[:3]: m[:3] for m in _MONTHS}, "sept": "sep",
    **{d: d[:3] for d in _DAYS}, **{d[:3]: d[:3] for d in _DAYS},
}
_NAMES = re.compile(r"\b(" + "|".join(sorted(_NAME_FORMS, key=len, reverse=True)) + r")\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,:/]\d+)*")
_RELATIVE_DAYS = re.compile(r"\b(today|tomorrow|yesterday|tonight)\b", re.IGNORECASE)
_SPECIFIC = re.compile(r"\d|@|[$€£¥%]")
# Sentences about the search itself, not about the user's work: never need a citation.
_ABOUT_SEARCH = re.compile(
    r"\b(could ?n[o']t|cannot|can't|unable to|did ?n[o']t find|no (?:matching |relevant )?"
    r"(?:emails?|pages?|tickets?|issues?|results?|messages?))\b",
    re.IGNORECASE,
)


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
    # True while the follow-up check still runs (the answer event); the check_update event
    # then carries the final marks. Stored messages saved before then keep True.
    pending: bool = False


class SentenceVerdict(BaseModel):
    index: int
    states_specific_fact: bool
    backed_by_user_memory: bool
    cited_evidence_supports: bool


class JudgeResult(BaseModel):
    verdicts: list[SentenceVerdict]


def split_sentences(answer: str) -> list[str]:
    """Sentences, each with its own citation tags. A tag written after the full stop belongs to
    the sentence before it: a part made only of tags joins the previous sentence, and tags that
    open a longer part move back to the previous sentence of the same line (a line that starts
    with a tag keeps it)."""
    sentences: list[str] = []
    for line in answer.splitlines():
        line = _GLUED_TAG.sub(r"\1 ", line.strip())
        if not line:
            continue
        line_start = len(sentences)
        for part in _SPLIT.split(line):
            part = part.strip()
            if not part:
                continue
            if sentences and _ONLY_TAGS.match(part):
                sentences[-1] = f"{sentences[-1]} {part}"
                continue
            if len(sentences) > line_start:
                leading = _LEADING_TAGS.match(part)
                if leading:
                    sentences[-1] = f"{sentences[-1]} {leading.group(1).strip()}"
                    part = part[leading.end():]
            sentences.append(part)
    return sentences


def extract_cite_ids(sentence: str) -> list[str]:
    ids: list[str] = []
    for group in CITATION_GROUP.findall(sentence):
        ids.extend(part.strip() for part in group.split(","))
    return ids


def strip_citations(sentence: str) -> str:
    """The sentence without its [GMAIL-1] tags ("Friday [GMAIL-1]." -> "Friday.")."""
    text = " ".join(CITATION_GROUP.sub(" ", sentence).split())
    return re.sub(r"\s+([.,;:!?])", r"\1", text)


def looks_factual(sentence: str) -> bool:
    """A specific fact that should come from a source: a number, date, amount, address or
    weekday/month. Statements about the search itself ("I could not find ...") are not."""
    text = strip_citations(sentence)
    if _ABOUT_SEARCH.search(text):
        return False
    return bool(_SPECIFIC.search(text) or _NAMES.search(text) or _RELATIVE_DAYS.search(text))


def _normal(text: str) -> str:
    text = _NAMES.sub(lambda m: _NAME_FORMS[m.group(1).lower()], text.lower())
    return re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", text)


def details_found(sentence: str, cited_texts: list[str]) -> bool:
    """Every number, month and weekday in the sentence appears in the cited text."""
    sentence_text = _normal(strip_citations(sentence))
    evidence = _normal(" ".join(cited_texts))
    details = [n.rstrip(".,:/") for n in _NUMBER.findall(sentence_text)]
    details += [m.group(1) for m in _NAMES.finditer(sentence_text)]
    return all(detail in evidence for detail in details if detail)


# ---------- stage 1: in code, with the answer ----------


@dataclass(frozen=True)
class FollowUp:
    """What the follow-up check looks at: cited sentences (index -> valid ids) and uncited
    facts that may come from the user's memories."""

    cited: dict[int, list[str]]
    uncited_facts: list[int]

    @property
    def needed(self) -> bool:
        return bool(self.cited or self.uncited_facts)


def plan_follow_up(sentences: list[str], ranked: list[Evidence], memories: list[str]) -> FollowUp:
    valid_ids = {e.cite_id for e in ranked if e.cite_id}
    cited: dict[int, list[str]] = {}
    uncited_facts: list[int] = []
    for index, sentence in enumerate(sentences):
        ids = [c for c in extract_cite_ids(sentence) if c in valid_ids]
        if ids:
            cited[index] = ids
        elif not extract_cite_ids(sentence) and memories and looks_factual(sentence):
            uncited_facts.append(index)
    return FollowUp(cited, uncited_facts)


def quick_check(sentences: list[str], ranked: list[Evidence], memories: list[str]) -> AnswerCheck:
    """Instant marks: invalid citation ids; specific facts without a citation (only when no
    memories were recalled: with memories, the follow-up decides, so a mark never appears
    and then disappears). pending: the follow-up still has work to do."""
    valid_ids = {e.cite_id for e in ranked if e.cite_id}
    checks: list[SentenceCheck] = []
    for sentence in sentences:
        cited = extract_cite_ids(sentence)
        issues: list[CitationIssue] = []
        if any(c not in valid_ids for c in cited):
            issues.append(CitationIssue.INVALID)
        if not cited and ranked and not memories and looks_factual(sentence):
            issues.append(CitationIssue.MISSING)
        checks.append(SentenceCheck(text=sentence, verified=not issues, issues=issues))
    follow_up = plan_follow_up(sentences, ranked, memories)
    return AnswerCheck(checked=not follow_up.needed, sentences=checks, pending=follow_up.needed)


# ---------- stage 2: after the answer is shown ----------


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _with_issue(check: SentenceCheck, issue: CitationIssue | None, remove: CitationIssue | None = None) -> SentenceCheck:
    issues = [i for i in check.issues if i != remove]
    if issue is not None and issue not in issues:
        issues.append(issue)
    return SentenceCheck(text=check.text, verified=not issues, issues=issues)


async def _judge(
    sentences: list[str], ranked: list[Evidence], memories: list[str]
) -> dict[int, SentenceVerdict] | None:
    """The LLM judge on just these sentences (numbered from 1). None if it failed."""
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
        return None
    verdicts = {v.index: v for v in result.verdicts}
    if set(verdicts) != set(range(1, len(sentences) + 1)):
        log.warning("citation_judge_incomplete", expected=len(sentences), got=len(verdicts))
        return None
    return verdicts


async def final_check(
    quick: AnswerCheck,
    ranked: list[Evidence],
    memories: list[str],
    evidence_vectors: dict[str, list[float]],
) -> AnswerCheck:
    """The follow-up: weak support for cited sentences, and uncited facts from memory."""
    settings = get_settings()
    sentences = [c.text for c in quick.sentences]
    follow_up = plan_follow_up(sentences, ranked, memories)
    checks = list(quick.sentences)
    if not follow_up.needed:
        return AnswerCheck(checked=True, sentences=checks, pending=False)

    by_id = {e.cite_id: e for e in ranked if e.cite_id}
    to_embed = [strip_citations(sentences[i]) for i in follow_up.cited] + [
        strip_citations(sentences[i]) for i in follow_up.uncited_facts
    ]
    memory_texts = memories if follow_up.uncited_facts else []
    try:
        vectors = await embed_many(to_embed + memory_texts, kind="citation_check")
    except Exception:
        log.exception("citation_embedding_failed")
        vectors = []
    sentence_vectors = dict(zip([*follow_up.cited, *follow_up.uncited_facts], vectors, strict=False))
    memory_vectors = vectors[len(to_embed):]

    borderline: list[int] = []
    decided = {"supported": 0, "weak": 0, "from_memory": 0}
    for index, ids in follow_up.cited.items():
        vector = sentence_vectors.get(index)
        scores = [_cosine(vector, evidence_vectors[i]) for i in ids if vector and i in evidence_vectors]
        score = max(scores) if scores else None
        texts = [f"{by_id[i].title} {by_id[i].snippet}" for i in ids]
        if score is not None and score >= settings.citation_support_high and details_found(sentences[index], texts):
            decided["supported"] += 1
        elif score is not None and score < settings.citation_support_low:
            checks[index] = _with_issue(checks[index], CitationIssue.WEAK)
            decided["weak"] += 1
        else:
            borderline.append(index)
    for index in follow_up.uncited_facts:
        vector = sentence_vectors.get(index)
        best = max((_cosine(vector, m) for m in memory_vectors), default=0.0) if vector else 0.0
        if best >= settings.citation_memory_support:
            decided["from_memory"] += 1
        else:
            borderline.append(index)

    judged = True
    if borderline:
        verdicts = await _judge([sentences[i] for i in borderline], ranked, memories)
        if verdicts is None:
            judged = False
        else:
            for n, index in enumerate(borderline, start=1):
                verdict = verdicts[n]
                if not verdict.states_specific_fact:
                    continue
                if index in follow_up.cited and not verdict.cited_evidence_supports:
                    checks[index] = _with_issue(checks[index], CitationIssue.WEAK)
                if index in follow_up.uncited_facts and not verdict.backed_by_user_memory:
                    checks[index] = _with_issue(checks[index], CitationIssue.MISSING)
    log.info(
        "citation_checked",
        sentences=len(checks),
        flagged=sum(not c.verified for c in checks),
        judged_sentences=len(borderline),
        **decided,
    )
    return AnswerCheck(checked=judged, sentences=checks, pending=False)
