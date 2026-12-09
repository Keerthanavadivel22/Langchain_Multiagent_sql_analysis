"""LangGraph workflow.

    START -> supervisor -> [sql] -> [analyst] -> [visualization] -> finalizer -> END

The supervisor decides which of the bracketed steps run.  Routing happens in
conditional edges directly after each node; the original needed two extra
nodes (dispatcher + advance) per step, each of which wrote a full state
checkpoint.
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agent.analyst_agent import analyst_agent_node
from agent.finalizer import finalize_response
from agent.sql_agent import sql_agent_node
from agent.state import AgentState
from agent.supervisor import supervisor_plan
from agent.visualization_agent import visualization_agent_node

STEPS = ("sql", "analyst", "visualization")


def route_next(state: AgentState) -> str:
    plan = state.get("plan") or []
    index = state.get("step_index", 0)
    if index < len(plan) and plan[index] in STEPS:
        return plan[index]
    return "finalizer"


def build_graph(checkpointer=None):
    """Compile the workflow; pass a checkpointer to enable per-thread memory."""
    workflow = StateGraph(AgentState)
    workflow.add_node("supervisor", supervisor_plan)
    workflow.add_node("sql", sql_agent_node)
    workflow.add_node("analyst", analyst_agent_node)
    workflow.add_node("visualization", visualization_agent_node)
    workflow.add_node("finalizer", finalize_response)

    workflow.add_edge(START, "supervisor")
    targets = {name: name for name in (*STEPS, "finalizer")}
    for source in ("supervisor", *STEPS):
        workflow.add_conditional_edges(source, route_next, targets)
    workflow.add_edge("finalizer", END)
    return workflow.compile(checkpointer=checkpointer)
