from pathlib import Path
from typing import Any

from app.agent.evidence import format_evidence
from app.agent.state import AgentState
from app.services import llm

SYSTEM_PROMPT = (
    Path(__file__).resolve().parents[1] / "prompts" / "answer.md"
).read_text(encoding="utf-8")


async def generate_answer(state: AgentState) -> dict[str, Any]:
    recent = "\n".join(
        f"{m['role']}: {m['content']}" for m in state.get("recent_messages", [])
    )
    errors = "\n".join(state.get("errors", []))
    memories = "\n".join(state.get("memories", []))
    prompt = (
        f"Retrieval route: {state['plan'].route.value}\n\n"
        f"<conversation_summary>\n{state.get('summary') or '(none)'}\n</conversation_summary>\n\n"
        f"<recent_messages>\n{recent or '(none)'}\n</recent_messages>\n\n"
        f"<user_memories>\n{memories or '(none)'}\n</user_memories>\n\n"
        f"<evidence>\n{format_evidence(state.get('ranked', []))}\n</evidence>\n\n"
        f"<source_errors>\n{errors or '(none)'}\n</source_errors>\n\n"
        f"<question>\n{state['question']}\n</question>"
    )
    answer = await llm.generate(prompt, system=SYSTEM_PROMPT)
    return {"answer": answer}


async def return_answer(state: AgentState) -> dict[str, Any]:
    return {"sources": state.get("ranked", [])}