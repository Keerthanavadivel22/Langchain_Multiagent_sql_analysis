
import json

from langchain_core.messages import HumanMessage, SystemMessage

from agent.state import AgentState
from models.ollama_models import analyst_llm
from prompts.analyst_prompt import ANALYST_SYSTEM_PROMPT


def analyst_agent_node(state: AgentState) -> dict:

    question = state.get("user_request", "")
    database_schema = state.get("database_schema", "")

    datasets = list(state.get("sql_datasets", []))

    # Backward compatibility
    if not datasets and state.get("sql_rows"):
        datasets.append({
            "query": state.get("sql_query", ""),
            "columns": state.get("sql_columns", []),
            "rows": state.get("sql_rows", []),
            "row_count": len(state.get("sql_rows", [])),
        })

    print("\n========== BUSINESS ANALYST AGENT ==========")
    print("Business Question:", question)
    print("Initial datasets:", len(datasets))

    # Skip analysis when SQL data is unavailable.
    if not datasets or not any(d.get("rows") for d in datasets):
        return {
            "analysis_result": (
                "Analysis skipped because no SQL result rows "
                "were available."
            ),
            "analysis_datasets": datasets,
        }

    payload = {
        "business_question": question,
        "database_schema": database_schema,
        "sql_datasets": datasets,
    }

    messages = [
        SystemMessage(content=ANALYST_SYSTEM_PROMPT),
        HumanMessage(
            content=json.dumps(
                payload,
                default=str,
                ensure_ascii=False,
            )
        ),
    ]

    try:
        response = analyst_llm.invoke(messages)

        if not isinstance(response.content, str):
            raise ValueError("Analyst returned non-text content.")

        # No JSON parsing. Analyst returns plain text.
        analysis = response.content.strip()

        # Remove optional Markdown code fences.
        if analysis.startswith("```"):
            lines = analysis.splitlines()

            if lines[-1].strip() == "```":
                analysis = "\n".join(lines[1:-1]).strip()

        if not analysis:
            raise ValueError("Analyst returned an empty response.")

        print("\n[ANALYST SUCCESS]")
        print(analysis)

        return {
            "analysis_result": analysis,
            "analysis_datasets": datasets,
        }

    except Exception as exc:

        error_message = (
            f"Business Analyst failed: "
            f"{type(exc).__name__}: {exc}"
        )

        print("[ANALYST ERROR]", error_message)

        return {
            "analysis_result": (
                "Business analysis could not be completed."
            ),
            "analysis_datasets": datasets,
            "errors": (
                list(state.get("errors", []))
                + [error_message]
            ),
        }
