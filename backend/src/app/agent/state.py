import operator
from typing import Annotated, TypedDict

from app.agent.citations import AnswerCheck
from app.agent.evidence import Evidence
from app.agent.plan import RetrievalPlan


class AgentState(TypedDict, total=False):
    question: str
    user_id: str
    connected: list[str]
    summary: str | None
    recent_messages: list[dict[str, str]]
    plan: RetrievalPlan
    evidence: Annotated[list[Evidence], operator.add]
    errors: Annotated[list[str], operator.add]
    merged: list[Evidence]
    ranked: list[Evidence]
    answer: str
    sources: list[Evidence]
    memories: list[str]
    conversation_id: str
    user_message_id: str
    citation_check: AnswerCheck