import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.agent.plan import RetrievalPlan
from app.api.deps import get_current_user_id
from app.api.limits import limit_chat
from app.core import turn_trace
from app.db.models import MessageRole
from app.jobs.enqueue import enqueue_turn_followups
from app.realtime.turn import (
    Followups,
    evidence_counts,
    final_check_for,
    graph_input_for,
    remove_failed_question,
    run_graph,
)
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.conversations import TurnMetadata
from app.services import conversations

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
        start = await conversations.start_turn(user_id, body.conversation_id, body.question)
        if start is None:
            turn.failed("failed", "conversation_not_found")
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation_id, user_message_id = start.conversation_id, start.user_message_id
        turn.conversation(str(conversation_id))

        async def plan_ready(plan: RetrievalPlan, decided_by: str) -> None:
            # No plan event over HTTP: time_to_plan_ms is when the plan is ready.
            turn.plan_sent(plan.route.value, [s.source.value for s in plan.steps], decided_by)

        try:
            result = await run_graph(graph_input_for(user_id, body.question, start), plan_ready)
            answer = result["answer"]
            sources = result.get("sources", [])
            check = result["citation_check"]
            if check.pending:  # no check_update over HTTP: finish the check before responding
                check = await final_check_for(
                    Followups(conversation_id, user_message_id, user_message_id, check=check,
                              ranked=result.get("ranked", []), memories=result.get("memories", []),
                              evidence_vectors=result.get("evidence_vectors", {}))
                )
            meta = TurnMetadata.build(result["plan"], sources, check)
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
