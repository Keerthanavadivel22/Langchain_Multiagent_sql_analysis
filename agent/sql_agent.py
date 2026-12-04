
import json

from langchain_core.messages import HumanMessage, SystemMessage

from agent.state import AgentState
from agent.action_parser import parse_agent_action
from models.ollama_models import sql_llm
from tools.task_tools import (
    get_available_tools,
    execute_agent_tool,
)


MAX_ITERATIONS = 8

SQL_AGENT_PROMPT = """
You are an autonomous MySQL database agent.

Your job is to understand the user's question, select the
appropriate tool, inspect its result, and continue until
you can answer the question.

AVAILABLE TOOLS:
{tools}

ACTION FORMAT:
Return exactly one JSON object:

{
    "action": "tool_name",
    "arguments": {}
}

For SQL execution:

{
    "action": "execute_sql",
    "arguments": {
        "query": "SELECT ..."
    }
}

RULES:

1. Choose inspect_database for questions about:
   - Tables
   - Columns
   - Primary keys
   - Foreign keys
   - Database structure

2. Choose execute_sql for questions about:
   - Business records
   - Revenue
   - Customers
   - Orders
   - Aggregations
   - Filtering and sorting

3. You may call multiple tools in sequence.
4. Read the actual tool results before deciding the next action.
5. Use only tables and columns present in the inspected schema.
6. Never invent database results.
7. execute_sql accepts only read-only SELECT or WITH queries.
8. Never generate database modification statements.

AFTER RECEIVING TOOL RESULTS:

- If more information is needed, return another tool action.
- If the question is fully answered, return:

{
    "action": "final_answer",
    "arguments": {
        "answer": "Your answer based on actual tool results."
    }
}

Return JSON only. Do not use Markdown code fences.
"""


def sql_agent_node(state: AgentState) -> dict:

    question = state["user_request"] # type: ignore
    errors = list(state.get("errors", []))

    tools_description = get_available_tools()

    system_prompt = SQL_AGENT_PROMPT.replace(
    "{tools}",
    tools_description
)

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=question),
    ]

    print("\n========== AUTONOMOUS SQL AGENT ==========")
    print("Question:", question)

    generated_query = ""
    final_result = None
    final_answer = ""

    try:

        for iteration in range(1, MAX_ITERATIONS + 1):

            print(f"\n[AGENT ITERATION {iteration}]")

            response = sql_llm.invoke(messages)

            if not isinstance(response.content, str):
                raise ValueError("Model returned non-text content.")

            print("[MODEL RESPONSE]", response.content)

            action_data = parse_agent_action(response.content)

            action = action_data["action"]
            arguments = action_data["arguments"]

            # Final answer
            if action == "final_answer":

                answer = arguments.get("answer")

                if not isinstance(answer, str) or not answer.strip():
                    raise ValueError("Invalid final answer.")

                final_answer = answer

                print("\n[AGENT] Final answer generated.")

                break

            # Execute selected tool
            print("[SELECTED TOOL]", action)

            if action == "execute_sql":
                generated_query = arguments["query"]

            tool_output = execute_agent_tool(
                action,
                arguments
            )

            print("[TOOL RESULT]", str(tool_output)[:2000])

            # Keep track of successful SQL results.
            if action == "execute_sql":

                parsed_result = json.loads(tool_output)

                if parsed_result.get("success") is True:
                    final_result = parsed_result

            # Send actual tool output back to the model.
            messages.append(
                HumanMessage(content=(
                    f"TOOL EXECUTION RESULT:\n"
                    f"Tool: {action}\n"
                    f"Result:\n{tool_output}\n\n"
                    "Now decide the next action. "
                    "Return JSON only."
                ))
            )

        else:
            raise RuntimeError(
                f"Agent reached maximum of {MAX_ITERATIONS} iterations."
            )

        if not final_answer:
            raise RuntimeError(
                "Agent stopped without producing a final answer."
            )

        return {
            "sql_query": generated_query,
            "sql_columns": (
                final_result.get("columns", [])
                if final_result else []
            ),
            "sql_rows": (
                final_result.get("rows", [])
                if final_result else []
            ),
            "analysis_result": final_answer,
            "errors": errors,
        }

    except Exception as exc:

        error_message = (
            f"Autonomous SQL Agent failed: "
            f"{type(exc).__name__}: {exc}"
        )

        print("\n[AGENT ERROR]", error_message)

        return {
            "sql_query": generated_query,
            "sql_columns": [],
            "sql_rows": [],
            "analysis_result": "",
            "errors": errors + [error_message],
        }
