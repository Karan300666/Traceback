import asyncio
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.agent.graph import graph
from app.api.deps import get_current_user_id
from app.api.limits import limit_chat
from app.core.config import get_settings
from app.db.models import MessageRole
from app.jobs.enqueue import enqueue_turn_followups
from app.realtime.turn import remove_failed_question
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.conversations import TurnMetadata
from app.services import connections, conversations

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse, dependencies=[Depends(limit_chat)])
async def chat(
    body: ChatRequest,
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
) -> ChatResponse:
    if body.conversation_id is None:
        conversation_id = await conversations.create_conversation(
            user_id, conversations.make_title(body.question)
        )
    else:
        if not await conversations.conversation_exists(user_id, body.conversation_id):
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation_id = body.conversation_id

    user_message_id = await conversations.add_message(
        conversation_id, MessageRole.USER, body.question
    )
    try:
        async with asyncio.timeout(get_settings().turn_timeout_seconds):
            result = await graph.ainvoke(
                {
                    "question": body.question,
                    "user_id": str(user_id),
                    "conversation_id": str(conversation_id),
                    "user_message_id": str(user_message_id),
                    "connected": await connections.connected_sources(user_id),
                }
            )
        answer = result["answer"]
        sources = result.get("sources", [])
        meta = TurnMetadata.build(result["plan"], sources, result["citation_check"])
        assistant_message_id = await conversations.add_message(
            conversation_id, MessageRole.ASSISTANT, answer, meta.to_json()
        )
    except Exception as exc:
        # Nothing was answered: drop the question so a retry does not duplicate it.
        await remove_failed_question(user_id, conversation_id, user_message_id)
        if isinstance(exc, TimeoutError):
            raise HTTPException(504, "The answer took too long. Please try again.") from exc
        raise
    await enqueue_turn_followups(user_id, conversation_id, user_message_id, assistant_message_id)
    return ChatResponse(
        answer=answer,
        route=meta.route.value,
        sources=sources,
        conversation_id=conversation_id,
        check=meta.check,
    )