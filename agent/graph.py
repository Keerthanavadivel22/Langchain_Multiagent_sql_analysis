from langgraph.graph import StateGraph, START, END
from agent.state import AgentState
from agent.supervisor import supervisor_plan, finalize_response
from agent.sql_agent import sql_agent_node
from agent.analyst_agent import analyst_agent_node
from agent.visualization_agent import visualization_agent_node


def _dispatch(state: AgentState) -> str:
    plan = state.get("plan", [])
    index = state.get("step_index", 0)
    if index >= len(plan):
        return "finalizer"
    return plan[index]


def _advance(state: AgentState) -> dict:
    return {"step_index": state.get("step_index", 0) + 1}


def build_graph():
    workflow = StateGraph(AgentState)

    workflow.add_node("supervisor", supervisor_plan)
    workflow.add_node("dispatcher", lambda state: {})
    workflow.add_node("sql", sql_agent_node)
    workflow.add_node("analyst", analyst_agent_node)
    workflow.add_node("visualization", visualization_agent_node)
    workflow.add_node("advance", _advance)
    workflow.add_node("finalizer", finalize_response)

    workflow.add_edge(START, "supervisor")
    workflow.add_edge("supervisor", "dispatcher")

    workflow.add_conditional_edges(
        "dispatcher",
        _dispatch,
        {
            "sql": "sql",
            "analyst": "analyst",
            "visualization": "visualization",
            "finalizer": "finalizer",
        },
    )

    for node_name in ("sql", "analyst", "visualization"):
        workflow.add_edge(node_name, "advance")
    workflow.add_edge("advance", "dispatcher")
    workflow.add_edge("finalizer", END)

    return workflow.compile()
