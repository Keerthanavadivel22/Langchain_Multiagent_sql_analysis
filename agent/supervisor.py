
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

    question = state.get("user_request", "").strip()

    if not question:
        return {
            "plan": ["sql"],
            "step_index": 0,
            "errors": ["Empty user request."],
        }

    try:
        response = supervisor_llm.invoke([
            SystemMessage(content=SUPERVISOR_SYSTEM_PROMPT),
            HumanMessage(content=(
                "Classify this user request. "
                "Return only the required JSON fields.\n\n"
                f"USER REQUEST: {question}"
            )),
        ])

        if not isinstance(response.content, str):
            raise ValueError("Supervisor returned non-text content.")

        classification = _extract_json(response.content)

        needs_sql = classification.get("needs_sql") is True
        # Explicit business-analysis intent
        analysis_pattern = (
            r"\b(analyze|analyse|analysis|investigate|"
            r"insights?|trends?|patterns?|anomalies|"
            r"recommend|recommendations|interpret|"
            r"explain|why|business performance)\b"
        )

        needs_analysis = bool(
            re.search(analysis_pattern, question, re.IGNORECASE)
        )

        needs_visualization = (
            classification.get("needs_visualization") is True
        )

        # This application answers database-related requests.
        # Always run SQL before any specialist that needs its results.
        needs_sql = True

        steps = ["sql"]

        if needs_analysis:
            steps.append("analyst")

        if needs_visualization:
            steps.append("visualization")

        print("\n========== SUPERVISOR CLASSIFICATION ==========")
        print("User request:", question)
        print("Reason:", classification.get("reason", "Not provided"))
        print("SQL required:", needs_sql)
        print("Analysis required:", needs_analysis)
        print("Visualization required:", needs_visualization)
        print("Execution plan:", steps)

        return {
            "plan": steps,
            "step_index": 0,
            "errors": [],
        }

    except Exception as exc:

        print("[SUPERVISOR ERROR]", str(exc))

        # Safe fallback: do not run unnecessary specialist agents.
        return {
            "plan": ["sql"],
            "step_index": 0,
            "errors": [
                f"Supervisor classification failed: {exc}. "
                "Running SQL only."
            ],
        }


def finalize_response(state: AgentState) -> dict:

    print("\n========== FINAL RESPONSE AGENT ==========")

    sql_rows = state.get("sql_rows", [])
    sql_columns = state.get("sql_columns", [])
    sql_datasets = state.get("sql_datasets", [])

    # Recover the latest successful dataset if state fields are empty.
    if not sql_rows and sql_datasets:
        latest_result = sql_datasets[-1]
        sql_rows = latest_result.get("rows", [])
        sql_columns = latest_result.get("columns", [])

    sections = [
        f"User request: {state.get('user_request', '')}",
        f"Executed SQL: {state.get('sql_query', '')}",
        f"SQL columns: {sql_columns}",
        f"SQL rows: {sql_rows}",
        f"Analysis: {state.get('analysis_result', '')}",
        f"Chart URL: {state.get('chart_url', '')}",
        f"Actual chart type: {state.get('chart_type', 'Not created')}",
        f"SQL success: {state.get('sql_success', False)}",
        f"SQL error: {state.get('sql_error', '')}",
        f"Errors: {state.get('errors', [])}",
    ]

    FINALIZER_PROMPT = """
    You are the Final Response Agent of an Autonomous SQL Data Analyst.

    Your responsibility is to combine SQL results, business analysis,
    and visualization information into a clear final answer.

    Instructions:
    1. Understand the original user question.
    2. Present results in natural, professional language.
    3. Use Markdown tables for tabular data.
    4. Explain important findings using the supplied data.
    5. Never invent values or conclusions.
    6. Incorporate the Business Analysis when available.
    7. Include a chart link only when a chart URL exists.
    8. Never claim a chart was created if no chart URL exists.
    9. If SQL failed, explain the failure.
    10. If SQL succeeded but returned no rows, say no records were found.
    11. Do not expose internal agent execution details.

    For time-series analysis:
    - Check the actual chronological order.
    - Verify increases and decreases using the supplied values.
    - Do not repeat contradictory findings from the analysis.
    - Calculate differences correctly if discussing month-to-month changes.

    Return only the final user-facing answer.
    """

    try:
        response = supervisor_llm.invoke([
            SystemMessage(content=FINALIZER_PROMPT),
            HumanMessage(content="\n\n".join(sections))
        ])

        final_answer = response.content

        if not isinstance(final_answer, str) or not final_answer.strip():
            raise ValueError("Finalizer returned an empty response.")

        print("\n[FINAL RESPONSE]")
        print(final_answer)

        return {"final_answer": final_answer}

    except Exception as exc:
        print("[FINALIZER ERROR]", str(exc))

        # Fallback if the LLM finalizer fails.
        fallback = "\n\n".join(sections)

        return {
            "final_answer": (
                "I retrieved the database results, but could not "
                "generate the formatted final response.\n\n" + fallback
            ),
            "errors": state.get("errors", []) + [
                f"Finalizer failed: {exc}"
            ]
        }
