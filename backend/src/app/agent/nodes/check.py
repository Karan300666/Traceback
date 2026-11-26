from typing import Any

from app.agent.citations import (
    AnswerCheck,
    SentenceCheck,
    check_answer,
    split_sentences,
)
from app.agent.plan import Route
from app.agent.state import AgentState


async def check_citations(state: AgentState) -> dict[str, Any]:
    sentences = split_sentences(state.get("answer", ""))
    if state["plan"].route == Route.NO_RETRIEVAL or not sentences:
        return {
            "citation_check": AnswerCheck(
                checked=False,
                sentences=[SentenceCheck(text=s, verified=True, issues=[]) for s in sentences],
            )
        }
    result = await check_answer(sentences, state.get("ranked", []), state.get("memories", []))
    return {"citation_check": result}