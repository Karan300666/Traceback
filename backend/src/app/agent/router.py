"""Fast routing before the planner.

1. Rules: a message made only of greetings, thanks, acknowledgements or goodbyes is small talk.
   No model call.
2. Otherwise the planner decides (the semantic router is added in front of it separately).

A decision the router makes becomes an ordinary RetrievalPlan, so the plan event, the answer
prompt, the citation check and the saved metadata work the same as for a planned turn.
"""

import re
from enum import StrEnum

from pydantic import BaseModel

from app.agent.plan import RetrievalPlan, Route


class RouteLabel(StrEnum):
    SMALL_TALK = "small_talk"
    GENERAL = "general"
    NEEDS_SEARCH = "needs_search"
    NEEDS_MEMORY = "needs_memory"


class RouteDecision(BaseModel):
    label: RouteLabel
    method: str  # "rule" or "semantic"
    score: float | None  # semantic only: best similarity
    margin: float | None  # semantic only: lead over the next route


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


def plan_for(decision: RouteDecision) -> RetrievalPlan:
    """The plan a router decision stands for (only routes that skip the planner)."""
    if decision.label == RouteLabel.SMALL_TALK:
        return RetrievalPlan(
            reasoning="Small talk: answered directly, without searching.",
            route=Route.NO_RETRIEVAL,
            memory_query=None,
            steps=[],
        )
    raise ValueError(f"route {decision.label} needs the planner")
