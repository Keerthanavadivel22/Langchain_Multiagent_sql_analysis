import json
from langchain_core.messages import HumanMessage, SystemMessage
from agent.state import AgentState
from models.ollama_models import analyst_llm
from prompts.analyst_prompt import ANALYST_SYSTEM_PROMPT


def analyst_agent_node(state: AgentState) -> dict:
    rows = state.get("sql_rows", [])
    columns = state.get("sql_columns", [])
    if not rows:
        return {"analysis_result": "No rows were returned, so there is no result to analyse."}

    payload = {
        "question": state.get("user_request", ""),
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
    }
    response = analyst_llm.invoke([
        SystemMessage(content=ANALYST_SYSTEM_PROMPT),
        HumanMessage(content=json.dumps(payload, default=str, ensure_ascii=False))
    ])
    return {"analysis_result": response.content}
