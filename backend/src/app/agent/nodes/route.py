from typing import Any

from app.agent.router import plan_for, rule_route
from app.agent.state import AgentState


async def route_question(state: AgentState) -> dict[str, Any]:
    """Skip the planner when the route is obvious; otherwise leave the plan to the planner."""
    decision = rule_route(state["question"])
    if decision is None:
        return {}
    return {"route_decision": decision, "plan": plan_for(decision)}
