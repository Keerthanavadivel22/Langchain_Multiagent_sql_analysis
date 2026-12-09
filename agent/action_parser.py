"""Parse and validate the JSON action returned by the SQL agent model."""
from __future__ import annotations

import json
import re

ALLOWED_ACTIONS = {"inspect_database", "execute_sql", "final_answer"}


def _load_json(response: str) -> dict:
    text = response.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        braces = re.search(r"\{.*\}", text, flags=re.DOTALL)   # tolerate prose around JSON
        if not braces:
            raise ValueError("Model did not return a JSON object.") from None
        try:
            return json.loads(braces.group(0))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON returned by model: {exc}") from exc


def parse_agent_action(response: str) -> dict:
    """Return {"action": str, "arguments": dict} or raise ValueError."""
    if not isinstance(response, str) or not response.strip():
        raise ValueError("Empty response from SQL Agent.")

    data = _load_json(response)
    if not isinstance(data, dict):
        raise ValueError("Agent action must be a JSON object.")

    action = data.get("action")
    arguments = data.get("arguments")
    if arguments is None:      # small models often flatten the arguments
        arguments = {k: v for k, v in data.items() if k != "action"}
    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"Unsupported action: {action!r}")
    if not isinstance(arguments, dict):
        raise ValueError("Action arguments must be an object.")

    if action == "inspect_database":
        arguments = {}
    elif action == "execute_sql":
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("execute_sql requires a non-empty query string.")
        arguments = {"query": query}
    else:
        answer = arguments.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("final_answer requires a non-empty answer.")
        arguments = {"answer": answer}

    return {"action": action, "arguments": arguments}
