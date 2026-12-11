from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    """Graph state (checkpointed after every step, so it is kept lean).

    Compared with the original: row data lives only in ``sql_datasets`` (it
    used to be copied into sql_rows, sql_columns and analysis_datasets) and
    the schema text is cached outside the state.
    """

    # Short-term memory: the conversation of this thread
    messages: Annotated[list[AnyMessage], add_messages]
    user_request: str

    # Long-term memory notes for this user (loaded each turn)
    user_context: str
    saved_memories: list[str]

    # Which business database this thread last queried (follow-ups only reuse data from the same one)
    data_database: str

    # Supervisor
    plan: list[str]            # subset of: sql, analyst, visualization
    step_index: int
    schema_question: bool      # "show all tables": answered from the schema, no SQL
    reused_data: bool          # follow-up that reuses the previous result set

    # SQL agent: [{query, columns, rows (list of lists), row_count, truncated}]
    sql_datasets: list[dict]
    sql_query: str
    sql_success: bool
    sql_error: str

    # Business analyst
    analysis_result: str

    # Visualization
    chart_spec: dict           # {type, x, y, title, columns, rows, note}
    chart_type: str
    chart_url: str
    chart_id: str

    # Final response
    final_answer: str
    errors: list[str]
