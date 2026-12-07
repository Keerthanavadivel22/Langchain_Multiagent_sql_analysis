
import json
import re

from langchain_core.messages import HumanMessage, SystemMessage
from prompts.sql_prompt import SQL_AGENT_PROMPT
from agent.state import AgentState
from agent.action_parser import parse_agent_action
from models.ollama_models import sql_llm
from tools.task_tools import (
    get_available_tools,
    execute_agent_tool,
)


MAX_ITERATIONS = 8



def normalize_query(query: str) -> str:
    """Normalize SQL to detect repeated queries."""
    return re.sub(r"\s+", " ", query.strip()).rstrip(";").lower()


def parse_tool_output(output) -> dict:
    """Convert tool output into a dictionary."""
    if isinstance(output, dict):
        return output

    if isinstance(output, str):
        try:
            result = json.loads(output)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Tool returned invalid JSON: {exc}"
            ) from exc

        if not isinstance(result, dict):
            raise ValueError("Tool output must be a JSON object.")

        return result

    raise TypeError(
        f"Unsupported tool output type: {type(output).__name__}"
    )


def sql_agent_node(state: AgentState) -> dict:

    question = state["user_request"] # type: ignore
    errors = list(state.get("errors", []))

    system_prompt = SQL_AGENT_PROMPT.replace(
        "{tools}",
        get_available_tools()
    )

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=(
            f"USER QUESTION:\n{question}\n\n"
            "Start by inspecting the database for business-data "
            "questions. Use the actual schema for your SQL."
        )),
    ]

    print("\n========== AUTONOMOUS SQL AGENT ==========")
    print("Question:", question)

    # Track the agent's work.
    schema_result = None
    successful_results = []
    failed_queries = set()
    successful_queries = set()

    # Count repeated action attempts.
    repeated_failed_attempts = {}
    repeated_success_attempts = {}

    generated_query = ""
    sql_error = ""
    final_answer = ""

    try:

        for iteration in range(1, MAX_ITERATIONS + 1):

            print(f"\n[AGENT ITERATION {iteration}]")

            response = sql_llm.invoke(messages)

            if not isinstance(response.content, str):
                raise ValueError("Model returned non-text content.")

            print("[MODEL RESPONSE]", response.content)

            try:
                action_data = parse_agent_action(response.content)

            except (ValueError, json.JSONDecodeError) as exc:
                if successful_results:
                    print(
                        "[WARNING] Model returned invalid final JSON, "
                        "but successful SQL results are available."
                    )

                    final_answer = (
                        "SQL retrieval completed successfully. "
                        "Using the retrieved dataset."
                    )
                    break

                raise
            action = action_data["action"]
            arguments = action_data["arguments"]

            # ---------------------------------
            # FINAL ANSWER
            # ---------------------------------

            if action == "final_answer":

                # Do not accept a fabricated answer after all SQL
                # attempts failed and no successful query exists.
                if generated_query and not successful_results:
                    raise RuntimeError(
                        "The model attempted to finish without "
                        "a successful SQL result."
                    )

                final_answer = arguments["answer"]

                print("\n[AGENT] Final answer generated.")
                break

            # ---------------------------------
            # DATABASE INSPECTION
            # ---------------------------------

            if action == "inspect_database":

                if schema_result is not None:
                    print("[SKIPPED] Database schema already inspected.")

                    tool_output = json.dumps(schema_result, default=str)

                else:
                    print("[SELECTED TOOL] inspect_database")

                    raw_output = execute_agent_tool(
                        action,
                        arguments
                    )

                    tool_output = raw_output

                    schema_result = parse_tool_output(raw_output)

                    print(
                        "[SCHEMA RESULT]",
                        str(tool_output)[:2000]
                    )

            # ---------------------------------
            # SQL EXECUTION
            # ---------------------------------

            elif action == "execute_sql":

                query = arguments["query"]
                generated_query = query

                normalized_query = normalize_query(query)

                # Block a repeated failed query.
                if normalized_query in failed_queries:

                    repeated_failed_attempts[normalized_query] = (
                        repeated_failed_attempts.get(
                            normalized_query, 0
                        ) + 1
                    )

                    print(
                        "[BLOCKED] Agent repeated a failed SQL query."
                    )

                    if repeated_failed_attempts[normalized_query] >= 2:
                        raise RuntimeError(
                            "Agent repeatedly generated the same "
                            "failed SQL query. Stopping to prevent "
                            "an endless retry loop."
                        )

                    tool_output = json.dumps({
                        "success": False,
                        "error": (
                            "This exact SQL query has already failed. "
                            "Do not repeat it. Correct the query using "
                            "the previous database error, or provide "
                            "a final answer if the available evidence "
                            "is sufficient."
                        )
                    })

                # Block a repeated successful query.
                elif normalized_query in successful_queries:

                    repeated_success_attempts[normalized_query] = (
                        repeated_success_attempts.get(
                            normalized_query, 0
                        ) + 1
                    )

                    print(
                        "[BLOCKED] Agent repeated a successful SQL query."
                    )

                    if repeated_success_attempts[normalized_query] >= 2:
                        raise RuntimeError(
                            "Agent repeatedly requested an already "
                            "successful SQL query. Stopping the loop."
                        )

                    tool_output = json.dumps({
                        "success": False,
                        "error": (
                            "This exact SQL query has already succeeded. "
                            "Reuse its existing result. Do not execute "
                            "it again. If more information is needed, "
                            "write a different query that answers a "
                            "specific missing question."
                        ),
                        "existing_result_available": True
                    })

                else:

                    print("[SELECTED TOOL] execute_sql")
                    print("[GENERATED SQL]", query)

                    raw_output = execute_agent_tool(
                        action,
                        arguments
                    )

                    parsed_result = parse_tool_output(raw_output)

                    tool_output = json.dumps(
                        parsed_result,
                        default=str,
                        ensure_ascii=False
                    )

                    if parsed_result.get("success") is True:

                        successful_queries.add(normalized_query)

                        dataset = {
                            "query": query,
                            "columns": parsed_result.get("columns", []),
                            "rows": parsed_result.get("rows", []),
                            "row_count": parsed_result.get("row_count", 0),
                        }

                        successful_results.append(dataset)

                        print(
                            "[SQL SUCCESS] Rows:",
                            dataset["row_count"]
                        )

                    else:

                        failed_queries.add(normalized_query)

                        sql_error = str(
                            parsed_result.get("error", "Unknown SQL error")
                        )

                        print("[SQL FAILED]", sql_error)

            else:
                raise ValueError(f"Unsupported action: {action}")

            # ---------------------------------
            # SEND TOOL EVIDENCE BACK TO MODEL
            # ---------------------------------

            messages.append(
                HumanMessage(content=(
                    f"TOOL RESULT:\n{tool_output}\n\n"
                    "Review this actual result before deciding what "
                    "to do next.\n"
                    "If SQL failed, correct the query using the error. "
                    "Do not repeat failed or successful SQL queries.\n"
                    "If the available evidence is sufficient, return "
                    "final_answer.\n"
                    "Return JSON only."
                ))
            )

        else:
            raise RuntimeError(
                f"SQL Agent reached its maximum of {MAX_ITERATIONS} "
                "iterations."
            )

        if not final_answer:
            raise RuntimeError(
                "SQL Agent stopped without producing a final answer."
            )

        # Use the latest successful dataset for compatibility
        # with existing agents that read sql_rows/sql_columns.
        latest_result = (
            successful_results[-1]
            if successful_results else {}
        )

        return {
            "database_schema": (
                json.dumps(schema_result, default=str)
                if schema_result is not None else ""
            ),
            "sql_query": latest_result.get("query", ""),
            "sql_columns": latest_result.get("columns", []),
            "sql_rows": latest_result.get("rows", []),

            # Keep all successful datasets for later agents.
            "sql_datasets": successful_results,

            # Keep SQL retrieval output separate from analysis.
            "sql_agent_answer": final_answer,

            "sql_success": bool(successful_results),
            "sql_error": sql_error,

            "errors": errors,
        }

    except Exception as exc:

        error_message = (
            f"Autonomous SQL Agent failed: "
            f"{type(exc).__name__}: {exc}"
        )

        print("\n[AGENT ERROR]", error_message)

        return {
            "database_schema": (
                json.dumps(schema_result, default=str)
                if schema_result is not None else ""
            ),
            "sql_query": generated_query,
            "sql_columns": [],
            "sql_rows": [],
            "sql_datasets": successful_results,
            "sql_agent_answer": "",
            "sql_success": bool(successful_results),
            "sql_error": sql_error or error_message,
            "errors": errors + [error_message],
        }
