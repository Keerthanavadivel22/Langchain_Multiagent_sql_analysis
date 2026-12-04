
import json
import re


ALLOWED_ACTIONS = {
    "inspect_database",
    "execute_sql",
    "final_answer",
}


def parse_agent_action(response: str) -> dict:
    """Extract and validate an action from the LLM response."""

    if not isinstance(response, str) or not response.strip():
        raise ValueError("Empty response from SQL Agent.")

    match = re.search(
        r"```(?:json)?\s*(.*?)```",
        response,
        flags=re.IGNORECASE | re.DOTALL
    )

    if match:
        response = match.group(1).strip()

    try:
        action_data = json.loads(response)

    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON returned by model: {exc}"
        ) from exc

    if not isinstance(action_data, dict):
        raise ValueError("Agent action must be a JSON object.")

    action = action_data.get("action")
    arguments = action_data.get("arguments", {})

    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"Unsupported action: {action}")

    if not isinstance(arguments, dict):
        raise ValueError("Action arguments must be an object.")

    # Validate schema inspection.
    if action == "inspect_database":

        if arguments:
            raise ValueError(
                "inspect_database does not accept arguments."
            )

    # Validate SQL execution.
    elif action == "execute_sql":

        query = arguments.get("query")

        if not isinstance(query, str) or not query.strip():
            raise ValueError(
                "execute_sql requires a non-empty query string."
            )

    # Validate final answer.
    elif action == "final_answer":

        answer = arguments.get("answer")

        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(
                "final_answer requires a non-empty answer."
            )

    return {
        "action": action,
        "arguments": arguments
    }
