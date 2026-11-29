import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.agent.plan import RetrievalPlan
from app.api.deps import get_current_user_id
from app.api.limits import limit_chat
from app.core import turn_trace
from app.db.models import MessageRole
from app.jobs.enqueue import enqueue_turn_followups
from app.realtime.turn import evidence_counts, remove_failed_question, run_graph
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.conversations import TurnMetadata
from app.services import connections, conversations

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse, dependencies=[Depends(limit_chat)])
async def chat(
    body: ChatRequest,
    user_id: Annotated[uuid.UUID, Depends(get_current_user_id)],
    background: BackgroundTasks,
) -> ChatResponse:
    received_at = turn_trace.now()
    # The chat_turn span ends when the response is ready to send. A child of this request's
    # span: unlike a WebSocket, an HTTP request ends with its response.
    with turn_trace.chat_turn(uuid.uuid4().hex, "http", received_at) as turn:
        if body.conversation_id is None:
            conversation_id = await conversations.create_conversation(
                user_id, conversations.make_title(body.question)
            )
        else:
            if not await conversations.conversation_exists(user_id, body.conversation_id):
                turn.failed("failed", "conversation_not_found")
                raise HTTPException(status_code=404, detail="Conversation not found")
            conversation_id = body.conversation_id
        turn.conversation(str(conversation_id))

        user_message_id = await conversations.add_message(
            conversation_id, MessageRole.USER, body.question
        )

        async def plan_ready(plan: RetrievalPlan, decided_by: str) -> None:
            # No plan event over HTTP: time_to_plan_ms is when the plan is ready.
            turn.plan_sent(plan.route.value, [s.source.value for s in plan.steps], decided_by)

        try:
            result = await run_graph(
                {
                    "question": body.question,
                    "user_id": str(user_id),
                    "conversation_id": str(conversation_id),
                    "user_message_id": str(user_message_id),
                    "connected": await connections.connected_sources(user_id),
                },
                plan_ready,
            )
            answer = result["answer"]
            sources = result.get("sources", [])
            meta = TurnMetadata.build(result["plan"], sources, result["citation_check"])
            assistant_message_id = await conversations.add_message(
                conversation_id, MessageRole.ASSISTANT, answer, meta.to_json()
            )
        except Exception as exc:
            # Nothing was answered: drop the question so a retry does not duplicate it.
            turn.failed(turn_trace.outcome_for(exc), "timeout" if isinstance(exc, TimeoutError) else "run_failed")
            await remove_failed_question(user_id, conversation_id, user_message_id)
            if isinstance(exc, TimeoutError):
                raise HTTPException(504, "The answer took too long. Please try again.") from exc
            raise
        response = ChatResponse(
            answer=answer,
            route=meta.route.value,
            sources=sources,
            conversation_id=conversation_id,
            check=meta.check,
        )
        turn.answer_sent(**evidence_counts(result))

    # Runs after the response has been sent, so it never adds to the reply time.
    background.add_task(
        enqueue_turn_followups, user_id, conversation_id, user_message_id, assistant_message_id
    )
    return response
