import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.agent.citations import AnswerCheck
from app.agent.evidence import Evidence
from app.agent.plan import RetrievalPlan, Route, SearchStep
from app.db.models import MessageRole


class PlanOut(BaseModel):
    """Matches `Plan` in frontend/src/lib/types.ts."""

    route: Route
    reasoning: str
    steps: list[SearchStep]


class TurnMetadata(BaseModel):
    """What an assistant message stores in `messages.metadata`."""

    route: Route
    plan: PlanOut
    sources: list[Evidence]
    check: AnswerCheck

    @classmethod
    def build(
        cls, plan: RetrievalPlan, sources: list[Evidence], check: AnswerCheck
    ) -> "TurnMetadata":
        return cls(
            route=plan.route,
            plan=PlanOut(route=plan.route, reasoning=plan.reasoning, steps=plan.steps),
            sources=sources,
            check=check,
        )

    def to_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str | None
    summary: str | None
    created_at: datetime
    updated_at: datetime


class ConversationPage(BaseModel):
    items: list[ConversationOut]
    next_cursor: str | None


class MessageOut(BaseModel):
    id: uuid.UUID
    role: MessageRole  # serialized as "user" | "assistant"
    content: str
    created_at: datetime
    metadata: TurnMetadata | None  # always null for user messages


class MessagePage(BaseModel):
    items: list[MessageOut]
    next_cursor: str | None
