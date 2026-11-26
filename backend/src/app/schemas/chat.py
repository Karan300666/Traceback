import uuid

from pydantic import BaseModel, Field

from app.agent.citations import AnswerCheck
from app.agent.evidence import Evidence


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None


class ChatResponse(BaseModel):
    answer: str
    route: str
    sources: list[Evidence]
    conversation_id: uuid.UUID


class ChatResponse(BaseModel):
    answer: str
    route: str
    sources: list[Evidence]
    conversation_id: uuid.UUID
    check: AnswerCheck