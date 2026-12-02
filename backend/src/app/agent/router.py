"""Fast routing before the planner.

1. Rules: a message made only of greetings, thanks, acknowledgements or goodbyes is small talk.
   No model call.
2. Semantic: the question is embedded once and compared with the example questions in
   router_examples.toml. The best route is used only if it is close enough
   (ROUTER_MIN_SIMILARITY) and clearly ahead of the next route (ROUTER_MIN_MARGIN).
3. Otherwise, and for needs_search (only the planner writes search keywords), the planner decides.

A decision the router makes becomes an ordinary RetrievalPlan, so the plan event, the answer
prompt, the citation check and the saved metadata work the same as for a planned turn.
"""

import asyncio
import hashlib
import math
import re
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import structlog
from pydantic import BaseModel

from app.agent.plan import RetrievalPlan, Route
from app.core.config import get_settings
from app.services.embeddings import EMBEDDING_MODEL, embed_many

log = structlog.get_logger()

EXAMPLES_PATH = Path(__file__).resolve().parent / "router_examples.toml"
# A route's score is the mean of its TOP_K closest examples: steadier than the single closest.
TOP_K = 2


class RouteLabel(StrEnum):
    SMALL_TALK = "small_talk"
    GENERAL = "general"
    NEEDS_SEARCH = "needs_search"
    NEEDS_MEMORY = "needs_memory"


class RouteDecision(BaseModel):
    label: RouteLabel
    method: str  # "rule" or "semantic"
    score: float | None  # semantic only: the best route's score
    margin: float | None  # semantic only: lead over the next route
    # False: the semantic match was too weak or too close to call, so the planner decides.
    accepted: bool = True


# Whole-message small talk: one or more of these phrases and nothing else. Anything with a
# question about content ("thanks, and the invoice?") does not match and goes on to the planner.
_PHRASES = [
    r"hi+", r"hello+", r"hey+", r"hiya", r"howdy", r"yo", r"greetings", r"hey there", r"hi there",
    r"hello there", r"good (?:morning|afternoon|evening|night|day)", r"morning", r"evening",
    r"thanks?", r"thank you", r"thank u", r"thx", r"ty", r"tysm", r"cheers", r"many thanks",
    r"thanks a lot", r"thanks so much", r"thank you so much", r"thank you very much",
    r"much appreciated", r"appreciate it", r"i appreciate it",
    r"ok(?:ay)?", r"k", r"kk", r"cool", r"great", r"nice", r"perfect", r"awesome", r"got it",
    r"sounds good", r"all good", r"no worries", r"np", r"sure", r"alright", r"understood",
    r"that helps", r"that helped", r"that s helpful", r"that was helpful", r"very helpful",
    r"helpful", r"good job", r"well done", r"amazing", r"wonderful", r"brilliant", r"lovely",
    r"bye", r"goodbye", r"bye bye", r"see you", r"see ya", r"see you later", r"later",
    r"talk later", r"talk to you later", r"have a (?:good|nice|great) (?:day|night|weekend|one)",
    r"you too", r"take care",
    r"how are you(?: doing)?(?: today)?", r"how s it going", r"what s up", r"sup", r"how r u",
]
_SMALL_TALK = re.compile(r"^(?:(?:" + "|".join(_PHRASES) + r")(?: |$))+$")
_NON_WORD = re.compile(r"[^a-z]+")
MAX_SMALL_TALK_WORDS = 8


def normalize(question: str) -> str:
    """Lower case, letters only, single spaces ("Thanks!! :)" -> "thanks")."""
    return " ".join(_NON_WORD.sub(" ", question.lower()).split())


def is_small_talk(question: str) -> bool:
    text = normalize(question)
    if not text or len(text.split()) > MAX_SMALL_TALK_WORDS:
        return False
    return _SMALL_TALK.match(text + " ") is not None


def rule_route(question: str) -> RouteDecision | None:
    if is_small_talk(question):
        return RouteDecision(label=RouteLabel.SMALL_TALK, method="rule", score=None, margin=None)
    return None


# ---------- semantic routing ----------


@dataclass(frozen=True)
class ExampleIndex:
    key: str  # file hash + embedding model: a change in either means re-embedding
    version: int
    labels: list[RouteLabel]
    vectors: list[list[float]]  # unit length, so a dot product is the cosine similarity


def _unit(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else vector


Examples = tuple[str, int, list[tuple[RouteLabel, str]]]  # key, version, (label, text) pairs


def load_examples(path: Path = EXAMPLES_PATH) -> Examples:
    raw = path.read_bytes()
    data = tomllib.loads(raw.decode("utf-8"))
    examples = [(label, str(text)) for label in RouteLabel for text in data.get(label.value, [])]
    key = hashlib.sha256(raw + EMBEDDING_MODEL.encode()).hexdigest()[:16]
    return key, int(data.get("version", 0)), examples


_index: ExampleIndex | None = None
# The parsed file, reused while its size and modification time are unchanged: a question
# costs one stat() instead of reading, parsing and hashing the file.
_parsed: tuple[tuple[Path, int, int], Examples] | None = None
_lock: tuple[asyncio.AbstractEventLoop, asyncio.Lock] | None = None


def _current_examples() -> Examples:
    global _parsed
    path = EXAMPLES_PATH
    stat = path.stat()
    signature = (path, stat.st_size, stat.st_mtime_ns)
    if _parsed is None or _parsed[0] != signature:
        _parsed = (signature, load_examples(path))
    return _parsed[1]


def _embed_lock() -> asyncio.Lock:
    """One lock per event loop (each test runs its own loop; the app runs one)."""
    global _lock
    loop = asyncio.get_running_loop()
    if _lock is None or _lock[0] is not loop:
        _lock = (loop, asyncio.Lock())
    return _lock[1]


async def example_index() -> ExampleIndex:
    """The examples' vectors, embedded once per process in one batched call, and again only
    when the examples file or the embedding model changes (both are in the key).

    Questions arriving together wait for the same computation. If the embedding call fails,
    the error goes to the caller (the planner then decides) and the next question tries again.
    """
    global _index
    key, version, examples = _current_examples()
    if _index is not None and _index.key == key:
        return _index
    async with _embed_lock():
        if _index is None or _index.key != key:  # someone else may have finished meanwhile
            vectors = await embed_many([text for _, text in examples], kind="router_examples")
            _index = ExampleIndex(key, version, [label for label, _ in examples], [_unit(v) for v in vectors])
            log.info("router_examples_embedded", version=version, examples=len(examples))
        return _index


def route_scores(question_vector: list[float], index: ExampleIndex) -> dict[RouteLabel, float]:
    q = _unit(question_vector)
    by_label: dict[RouteLabel, list[float]] = {}
    for label, vector in zip(index.labels, index.vectors, strict=True):
        by_label.setdefault(label, []).append(sum(a * b for a, b in zip(q, vector, strict=True)))
    scores: dict[RouteLabel, float] = {}
    for label, sims in by_label.items():
        top = sorted(sims, reverse=True)[:TOP_K]
        scores[label] = sum(top) / len(top)
    return scores


def decide(scores: dict[RouteLabel, float], min_similarity: float, min_margin: float) -> RouteDecision:
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    label, best = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = best - runner_up
    return RouteDecision(
        label=label,
        method="semantic",
        score=best,
        margin=margin,
        accepted=best >= min_similarity and margin >= min_margin,
    )


def semantic_route(question_vector: list[float], index: ExampleIndex) -> RouteDecision:
    settings = get_settings()
    return decide(
        route_scores(question_vector, index), settings.router_min_similarity, settings.router_min_margin
    )


_RETRIEVAL_ROUTES = {Route.MEMORY.value, Route.EXTERNAL.value, Route.BOTH.value}


def skips_planner(decision: RouteDecision, previous_route: str | None) -> bool:
    """Whether the router's decision replaces the planner for this question."""
    if not decision.accepted or decision.label == RouteLabel.NEEDS_SEARCH:
        return False  # too uncertain, or needs search keywords, which only the planner writes
    # Right after a search, "and last week?" looks general but continues the search.
    follows_search = previous_route in _RETRIEVAL_ROUTES
    return not (decision.label == RouteLabel.GENERAL and follows_search)


def plan_for(decision: RouteDecision, question: str) -> RetrievalPlan:
    """The plan a router decision stands for (only routes that skip the planner)."""
    if decision.label == RouteLabel.SMALL_TALK:
        return RetrievalPlan(
            reasoning="Small talk: answered directly, without searching.",
            route=Route.NO_RETRIEVAL,
            memory_query=None,
            steps=[],
        )
    if decision.label == RouteLabel.GENERAL:
        return RetrievalPlan(
            reasoning="General question: answered directly, without searching your sources.",
            route=Route.NO_RETRIEVAL,
            memory_query=None,
            steps=[],
        )
    if decision.label == RouteLabel.NEEDS_MEMORY:
        return RetrievalPlan(
            reasoning="About you: answered from what you have told me, without searching your sources.",
            route=Route.MEMORY,
            memory_query=question,
            steps=[],
        )
    raise ValueError(f"route {decision.label} needs the planner")
