import operator
from typing import Annotated, TypedDict

from app.agent.citations import AnswerCheck
from app.agent.evidence import Evidence
from app.agent.plan import RetrievalPlan
from app.agent.router import RouteDecision


class AgentState(TypedDict, total=False):
    question: str
    user_id: str
    connected: list[str]
    summary: str | None
    recent_messages: list[dict[str, str]]
    route_decision: RouteDecision
    question_vector: list[float]
    previous_route: str | None  # route of the last answer in this conversation
    plan: RetrievalPlan
    plan_source: str  # who made the plan: rule, semantic or planner
    evidence: Annotated[list[Evidence], operator.add]
    errors: Annotated[list[str], operator.add]
    merged: list[Evidence]
    ranked: list[Evidence]
    evidence_vectors: dict[str, list[float]]  # cite_id -> vector, for the follow-up check
    answer: str
    sources: list[Evidence]
    memories: list[str]
    conversation_id: str
    user_message_id: str
    citation_check: AnswerCheck