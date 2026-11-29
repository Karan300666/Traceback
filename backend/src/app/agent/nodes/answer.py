from pathlib import Path
from typing import Any

from langgraph.config import get_stream_writer

from app.agent.evidence import format_evidence
from app.agent.router import RouteLabel
from app.agent.state import AgentState
from app.services import llm

SYSTEM_PROMPT = (
    Path(__file__).resolve().parents[1] / "prompts" / "answer.md"
).read_text(encoding="utf-8")


def build_answer_prompt(state: AgentState) -> str:
    """The variable part of the answer request (the static rules are SYSTEM_PROMPT)."""
    recent = "\n".join(
        f"{m['role']}: {m['content']}" for m in state.get("recent_messages", [])
    )
    errors = "\n".join(state.get("errors", []))
    memories = "\n".join(state.get("memories", []))
    return (
        f"Retrieval route: {state['plan'].route.value}\n\n"
        f"<conversation_summary>\n{state.get('summary') or '(none)'}\n</conversation_summary>\n\n"
        f"<recent_messages>\n{recent or '(none)'}\n</recent_messages>\n\n"
        f"<user_memories>\n{memories or '(none)'}\n</user_memories>\n\n"
        f"<evidence>\n{format_evidence(state.get('ranked', []))}\n</evidence>\n\n"
        f"<source_errors>\n{errors or '(none)'}\n</source_errors>\n\n"
        f"<question>\n{state['question']}\n</question>"
    )


async def generate_answer(state: AgentState) -> dict[str, Any]:
    decision = state.get("route_decision")
    small_talk = decision is not None and decision.label == RouteLabel.SMALL_TALK
    try:
        write = get_stream_writer()  # a no-op unless the caller streams "custom" events
    except RuntimeError:  # called outside a graph run
        write = None

    async def on_delta(text: str) -> None:
        if write is not None:
            write({"answer_delta": text})

    answer = await llm.generate(
        build_answer_prompt(state),
        system=SYSTEM_PROMPT,
        tier="small_talk" if small_talk else "answer",
        on_delta=on_delta,
    )
    return {"answer": answer}


async def return_answer(state: AgentState) -> dict[str, Any]:
    return {"sources": state.get("ranked", [])}
