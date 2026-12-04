
from tools.sql_tools import inspect_database, execute_sql


# Central registry of tools available to the SQL Agent.
SQL_TOOL_REGISTRY = {
    "inspect_database": {
        "tool": inspect_database,
        "description": (
            "Inspect the database and retrieve all tables, "
            "columns, primary keys, foreign keys and relationships."
        ),
        "arguments": {}
    },

    "execute_sql": {
        "tool": execute_sql,
        "description": (
            "Execute one read-only MySQL SELECT or WITH query. "
            "Returns columns, rows and row count."
        ),
        "arguments": {
            "query": "string"
        }
    }
}


def get_available_tools() -> str:
    """Return tool descriptions for the LLM."""

    descriptions = []

    for tool_name, details in SQL_TOOL_REGISTRY.items():
        descriptions.append({
            "name": tool_name,
            "description": details["description"],
            "arguments": details["arguments"]
        })

    import json
    return json.dumps(descriptions, indent=2)


def execute_agent_tool(tool_name: str, arguments: dict) -> str:
    """Execute a registered tool by name."""

    if tool_name not in SQL_TOOL_REGISTRY:
        raise ValueError(f"Unknown tool: {tool_name}")

    tool = SQL_TOOL_REGISTRY[tool_name]["tool"]

    return tool.invoke(arguments)
