

from typing import Annotated, TypedDict
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):

    messages: Annotated[list[AnyMessage], add_messages]

    user_request: str

    # Supervisor
    plan: list[str]
    step_index: int

    # SQL Agent
    database_schema: str
    sql_query: str
    sql_columns: list[str]
    sql_rows: list[dict]
    sql_datasets: list[dict]
    sql_success: bool
    sql_error: str
    sql_agent_answer: str

    # Business Analyst
    analysis_result: str
    analysis_datasets: list[dict]

    # Visualization
    chart_url: str
    chart_id: str
    chart_type: str

    # Final response
    final_answer: str

    # Errors
    errors: list[str]
    
