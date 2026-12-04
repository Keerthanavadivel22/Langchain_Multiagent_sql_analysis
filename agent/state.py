from typing import Annotated, TypedDict
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    user_request: str
    plan: list[str]
    step_index: int
    sql_query: str
    sql_columns: list[str]
    sql_rows: list[dict]
    analysis_result: str
    chart_url: str
    chart_id: str
    chart_type: str
    errors: list[str]
    final_answer: str
