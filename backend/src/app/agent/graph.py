from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from app.agent.nodes.answer import generate_answer, return_answer
from app.agent.nodes.check import check_citations
from app.agent.nodes.context import load_context
from app.agent.nodes.retrieval import (
    fetch_source,
    memory_search,
    merge_evidence,
    rank_results,
)
from app.agent.nodes.route import route_question
from app.agent.plan import Route
from app.agent.state import AgentState
from app.agent.tracing import source_of, traced


def route_after_plan(state: AgentState) -> list[Send] | str:
    plan = state["plan"]
    sends: list[Send] = []
    # route_question may have recalled memories already (in parallel with the planner).
    if plan.route in (Route.MEMORY, Route.BOTH) and "memories" not in state:
        same_query = plan.memory_query == state.get("question")
        sends.append(
            Send(
                "memory_search",
                {
                    "memory_query": plan.memory_query,
                    "user_id": state.get("user_id"),
                    # The router's vector of the question, when that is the query: no re-embedding.
                    "query_vector": state.get("question_vector") if same_query else None,
                },
            )
        )
    if plan.route in (Route.EXTERNAL, Route.BOTH):
        sends.extend(
            # The question's vector lets Notion pick among pages its title search cannot tell apart.
            Send("fetch_source", {"step": step, "user_id": state["user_id"],
                                  "question_vector": state.get("question_vector")})
            for step in plan.steps
        )
    return sends or "generate_answer"


def build_graph():  # type: ignore[no-untyped-def]
    builder = StateGraph(AgentState)

    builder.add_node("load_context", traced("load_context", load_context))
    builder.add_node("route_question", traced("route_question", route_question))
    builder.add_node("memory_search", traced("memory_search", memory_search))
    builder.add_node("fetch_source", traced("fetch_source", fetch_source, source_of))
    builder.add_node("merge_evidence", traced("merge_evidence", merge_evidence))
    builder.add_node("rank_results", traced("rank_results", rank_results))
    builder.add_node("generate_answer", traced("generate_answer", generate_answer))
    builder.add_node("check_citations", traced("check_citations", check_citations))
    builder.add_node("return_answer", traced("return_answer", return_answer))

    builder.add_edge(START, "load_context")
    builder.add_edge("load_context", "route_question")
    # route_question always makes the plan (rule, semantic router, or the planner inside it).
    builder.add_conditional_edges(
        "route_question",
        route_after_plan,
        ["memory_search", "fetch_source", "generate_answer"],
    )
    builder.add_edge("memory_search", "merge_evidence")
    builder.add_edge("fetch_source", "merge_evidence")
    builder.add_edge("merge_evidence", "rank_results")
    builder.add_edge("rank_results", "generate_answer")
    builder.add_edge("generate_answer", "check_citations")
    builder.add_edge("check_citations", "return_answer")
    builder.add_edge("return_answer", END)

    return builder.compile()


graph = build_graph()