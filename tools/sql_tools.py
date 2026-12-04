import re

import pandas as pd
import sqlparse
from langchain_core.tools import tool
import json
from database.connection import get_connection
from database.schema import get_database_schema

MAX_ROWS = 2000
BLOCKED_WORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "REPLACE", "GRANT", "REVOKE", "CALL", "EXEC", "EXECUTE", "LOAD",
    "INTO OUTFILE", "INTO DUMPFILE", "LOCK", "UNLOCK",
}


def validate_read_only_sql(query: str) -> str:
    """Validate that query is one SELECT or read-only CTE statement."""
    if not query or not query.strip():
        raise ValueError("SQL query cannot be empty.")

    cleaned = query.strip()
    statements = [s for s in sqlparse.split(cleaned) if s.strip()]
    if len(statements) != 1:
        raise ValueError("Only one SQL statement is allowed.")

    # Remove comments before checking the first keyword and blocked tokens.
    parsed = sqlparse.parse(cleaned)[0]
    normalized = sqlparse.format(
        cleaned, strip_comments=True, keyword_case="upper"
    ).strip()

    if not (normalized.startswith("SELECT") or normalized.startswith("WITH")):
        raise ValueError("Only SELECT or WITH ... SELECT queries are allowed.")

    # Reject dangerous keywords anywhere in the query. This is intentionally
    # conservative; DB-level SELECT-only permissions are the real protection.
    tokens = re.findall(r"[A-Z_]+", normalized.upper())
    found = BLOCKED_WORDS.intersection(tokens)
    if found:
        raise ValueError(f"Unsafe SQL keyword(s): {', '.join(sorted(found))}")

    if "--" in normalized or "/*" in normalized or "*/" in normalized:
        raise ValueError("SQL comments are not allowed.")

    return cleaned.rstrip(";").strip()


def query_to_dataframe(query: str) -> pd.DataFrame:
    safe_query = validate_read_only_sql(query)
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        # Wrap query to enforce a maximum result size without changing its logic.
        limited_query = f"SELECT * FROM ({safe_query}) AS agent_result LIMIT {MAX_ROWS}"
        cursor.execute(limited_query)
        rows = cursor.fetchall()
        columns = [description[0] for description in cursor.description] if cursor.description else []
        cursor.close()
        return pd.DataFrame(rows, columns=columns)
    finally:
        conn.close()



@tool
def inspect_database() -> str:
    """Inspect the MySQL database. Returns table names, columns, data types,
    primary keys, foreign keys, and relationships."""
    try:
        schema = get_database_schema()
        return json.dumps(schema, indent=2, default=str)
    except Exception as exc:
        return json.dumps({
            "success": False,
            "error": str(exc)
        })


@tool
def execute_sql(query: str) -> str:
    """Execute one read-only SELECT or WITH query against MySQL.
    Returns JSON containing success, columns, rows, and row_count.
    Maximum 2000 rows."""
    try:
        df = query_to_dataframe(query)

        rows = (
            df.astype(object)
            .where(df.notna(), None)
            .to_dict(orient="records")
        )

        return json.dumps({
            "success": True,
            "query": query,
            "columns": [str(column) for column in df.columns],
            "rows": rows,
            "row_count": len(rows)
        }, default=str)

    except Exception as exc:
        return json.dumps({
            "success": False,
            "query": query,
            "error": f"{type(exc).__name__}: {exc}"
        })
