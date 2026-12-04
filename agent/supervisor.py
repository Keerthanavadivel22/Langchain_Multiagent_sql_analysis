import json
import re
from langchain_core.messages import HumanMessage, SystemMessage
from .state import AgentState
from models.ollama_models import supervisor_llm
from prompts.supervisor_prompt import SUPERVISOR_SYSTEM_PROMPT


def _extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("Supervisor did not return JSON")
    return json.loads(match.group(0))


def supervisor_plan(state: AgentState) -> dict:
    question = state["user_request"] # type: ignore
    response = supervisor_llm.invoke([
        SystemMessage(content=SUPERVISOR_SYSTEM_PROMPT),
        HumanMessage(content=(
            "Plan the task. Return JSON only in this format: "
            '{"steps":["sql","analyst","visualization"]}. '
            "Use only steps needed, always include sql for database questions. "
            "Question: " + question
        ))
    ])
    try:
        plan = _extract_json(response.content) # type: ignore
        steps = plan.get("steps", [])
        allowed = {"sql", "analyst", "visualization"}
        steps = [step for step in steps if step in allowed]
        if "sql" not in steps:
            steps.insert(0, "sql")
        # Keep the execution order deterministic.
        ordered = [name for name in ("sql", "analyst", "visualization") if name in steps]
        return {"plan": ordered, "step_index": 0, "errors": []}
    except Exception:
        # Safe fallback: retrieve data only. User can explicitly ask for analysis/chart.
        return {"plan": ["sql"], "step_index": 0, "errors": [
            "Supervisor plan parsing failed; ran SQL retrieval only."
        ]}

def finalize_response(state: AgentState) -> dict:
    from langchain_core.messages import HumanMessage, SystemMessage

    sections = [
        f"User request: {state.get('user_request', '')}",
        f"Executed SQL: {state.get('sql_query', '')}",
        f"SQL columns: {state.get('sql_columns', [])}",
        f"SQL rows: {state.get('sql_rows', [])}",
        f"Analysis: {state.get('analysis_result', '')}",
        f"Chart URL: {state.get('chart_url', '')}",
        f"Errors: {state.get('errors', [])}",
        f"Actual chart type: {state.get('chart_type', 'Not created')}",
    ]

    FINALIZER_PROMPT = """
    You are the Final Response Agent of an Autonomous SQL Data Analyst.

    Your responsibility is to convert database results and analysis
    into a clear, meaningful response for the user.

    Follow these instructions:

    1. Understand the user's original question.
    2. Present results in natural, professional language.
    3. Never simply copy raw Python lists or dictionaries.
    4. Use Markdown tables when presenting tabular results.
    5. Explain what the retrieved data represents.
    6. Highlight important findings when supported by the data.
    7. Do not invent values, descriptions, or conclusions.
    8. If analysis is provided, incorporate its findings.
    9. If a chart URL is provided, include it.
    10. If SQL execution failed, explain the error instead of
        presenting the query as successful.
    11. If the result is empty, clearly say no records were found.
    12. Avoid mentioning internal agents, prompts, or execution steps.

    For database schema questions:
    - Present column names and data types in a Markdown table.
    - Explain the table structure briefly.
    - Do not invent column descriptions or constraints.
    Only describe the chart type recorded in Actual chart type.
    Never claim a pie chart was created if the actual chart type is bar.
    If no chart URL exists, do not claim that a chart was created.

    Return only the final user-facing answer.
    """

    response = supervisor_llm.invoke([
        SystemMessage(content=FINALIZER_PROMPT),
        HumanMessage(content="\n\n".join(sections))
    ])

    return {
        "final_answer": response.content
    }