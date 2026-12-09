"""Registry of the tools the SQL agent may call."""
from __future__ import annotations

import json

from tools.sql_tools import execute_sql, inspect_database

SQL_TOOL_REGISTRY = {
    "inspect_database": {
        "function": inspect_database,
        "description": "Return the database schema (tables, columns, keys). "
                       "The schema is already in the prompt; only call if missing.",
        "arguments": {},
    },
    "execute_sql": {
        "function": execute_sql,
        "description": "Run ONE read-only MySQL SELECT or WITH query. "
                       "Returns columns, rows and row count.",
        "arguments": {"query": "string"},
    },
}


def get_available_tools() -> str:
    return json.dumps(
        [{"name": name, "description": spec["description"], "arguments": spec["arguments"]}
         for name, spec in SQL_TOOL_REGISTRY.items()],
        separators=(",", ":"),
    )


def execute_agent_tool(tool_name: str, arguments: dict) -> dict:
    if tool_name not in SQL_TOOL_REGISTRY:
        raise ValueError(f"Unknown tool: {tool_name}")
    return SQL_TOOL_REGISTRY[tool_name]["function"](**arguments)
