import uuid
from typing import Any

from app.agent.state import AgentState
from app.services.conversations import load_thread_context


async def load_context(state: AgentState) -> dict[str, Any]:
    if "recent_messages" in state:  # already loaded with the question (conversations.start_turn)
        return {}
    conversation_id = state.get("conversation_id")
    user_message_id = state.get("user_message_id")
    if not conversation_id or not user_message_id:
        return {"summary": None, "recent_messages": []}
    summary, recent = await load_thread_context(
        uuid.UUID(conversation_id), uuid.UUID(user_message_id)
    )
    return {"summary": summary, "recent_messages": recent}