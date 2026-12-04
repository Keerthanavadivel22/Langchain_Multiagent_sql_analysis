import json
import re
import pandas as pd

from langchain_core.messages import HumanMessage, SystemMessage

from agent.state import AgentState
from prompts.visualization_prompt import VISUALIZATION_SYSTEM_PROMPT
from tools.datawrapper_tools import publish_datawrapper_chart
from models.ollama_models import visualization_llm


ALLOWED_CHART_TYPES = {"bar", "line", "pie", "scatter"}


def _parse_plan(content: str) -> dict:
    match = re.search(r"\{.*\}", content, flags=re.DOTALL)

    if not match:
        raise ValueError("Visualization model did not return JSON")

    return json.loads(match.group(0))


def _requested_chart_type(question: str) -> str | None:
    """Return a chart type only when the user explicitly requests one."""

    question = question.lower()

    patterns = {
        "pie": r"\bpie\s+chart\b|\bas\s+a\s+pie\b",
        "bar": r"\bbar\s+chart\b|\bas\s+a\s+bar\b",
        "line": r"\bline\s+chart\b|\bas\s+a\s+line\b",
        "scatter": r"\bscatter\s+(?:plot|chart)\b",
    }

    for chart_type, pattern in patterns.items():
        if re.search(pattern, question):
            return chart_type

    return None


def visualization_agent_node(state: AgentState) -> dict:

    rows = state.get("sql_rows", [])
    columns = state.get("sql_columns", [])
    errors = list(state.get("errors", []))

    if not rows:
        return {
            "errors": errors + [
                "No SQL rows available for visualization."
            ]
        }

    df = pd.DataFrame(rows, columns=columns)
    question = state.get("user_request", "")

    response = visualization_llm.invoke([
        SystemMessage(content=VISUALIZATION_SYSTEM_PROMPT),
        HumanMessage(content=json.dumps({
            "question": question,
            "columns": columns,
            "sample_rows": rows[:30],
        }, default=str))
    ])

    try:
        plan = _parse_plan(response.content)  # type: ignore

        model_chart_type = str(
            plan.get("chart_type", "bar")
        ).strip().lower()

        if model_chart_type not in ALLOWED_CHART_TYPES:
            model_chart_type = "bar"

        # An explicit user request overrides the model's choice.
        requested_type = _requested_chart_type(question)

        chart_type = requested_type or model_chart_type

        print("[VISUALIZATION PLAN]", plan)
        print("[MODEL CHART TYPE]", model_chart_type)
        print("[FINAL CHART TYPE]", chart_type)

        result = publish_datawrapper_chart(
            df=df,
            title=str(
                plan.get("title") or "SQL Data Analyst chart"
            ),
            chart_type=chart_type,
        )

        return {
            "chart_url": result["public_url"],
            "chart_id": result["chart_id"],
            "chart_type": chart_type,
        }

    except Exception as exc:
        error_message = f"Visualization failed: {exc}"
        print("[VISUALIZATION ERROR]", error_message)

        return {
            "errors": errors + [error_message]
        }