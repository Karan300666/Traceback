from typing import Any

from app.agent.citations import AnswerCheck, SentenceCheck, quick_check, split_sentences
from app.agent.plan import Route
from app.agent.state import AgentState


async def check_citations(state: AgentState) -> dict[str, Any]:
    """The instant check (code only). If it leaves work for the follow-up check (pending),
    that runs after the answer is sent (realtime/turn.py)."""
    sentences = split_sentences(state.get("answer", ""))
    if state["plan"].route == Route.NO_RETRIEVAL or not sentences:
        return {
            "citation_check": AnswerCheck(
                checked=False,
                sentences=[SentenceCheck(text=s, verified=True, issues=[]) for s in sentences],
            )
        }
    return {"citation_check": quick_check(sentences, state.get("ranked", []), state.get("memories", []))}
