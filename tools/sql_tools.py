"""Read-only SQL validation and execution.

Prompts are not a security boundary, so every query is validated here and
should ALSO run under a MySQL account that only has SELECT privileges.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from config import HIDDEN_TABLE_PREFIXES, HIDDEN_TABLES, get_settings
from database.connection import get_connection
from database.schema import get_database_schema, get_schema_text

BLOCKED_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "create", "truncate",
    "grant", "revoke", "call", "exec", "execute", "load", "lock", "unlock",
    "into", "outfile", "dumpfile", "handler", "prepare", "deallocate",
    "flush", "kill", "shutdown", "rename", "optimize", "analyze",
}
BLOCKED_SCHEMAS = {"information_schema", "mysql", "performance_schema", "sys"}
BLOCKED_FUNCTION_RE = re.compile(
    r"\b(sleep|benchmark|load_file|get_lock|release_lock)\s*\(", re.IGNORECASE
)
_LIMIT_AT_END_RE = re.compile(
    r"\blimit\s+(\d+)(?:\s*,\s*(\d+)|\s+offset\s+\d+)?\s*$", re.IGNORECASE
)


def _mask_literals(sql: str) -> str:
    """Replace the contents of '...' and "..." literals with 'x' (same length)."""
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch not in ("'", '"'):
            out.append(ch)
            i += 1
            continue
        quote = ch
        out.append(quote)
        i += 1
        closed = False
        while i < n:
            c = sql[i]
            if c == "\\" and i + 1 < n:           # backslash escape
                out.append("xx")
                i += 2
            elif c == quote:
                if i + 1 < n and sql[i + 1] == quote:   # doubled quote
                    out.append("xx")
                    i += 2
                else:
                    out.append(quote)
                    i += 1
                    closed = True
                    break
            else:
                out.append("x")
                i += 1
        if not closed:
            raise ValueError("Unterminated string literal in SQL.")
    return "".join(out)


def validate_read_only_sql(query: str) -> str:
    """Return the exact text that is safe to execute, or raise ValueError.

    The text that is validated is the text that is executed (no hidden
    comment tricks): comments other than ``-- `` line comments are rejected and
    line comments are removed.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("SQL query cannot be empty.")

    original = query.strip()
    masked = _mask_literals(original)

    # Remove "-- comment" line comments from both strings (same offsets).
    for match in reversed(list(re.finditer(r"--(?=\s|$)[^\n]*", masked))):
        original = original[:match.start()] + original[match.end():]
        masked = masked[:match.start()] + masked[match.end():]

    if re.search(r"/\*|\*/|#", masked):
        raise ValueError("SQL comments (/* */ and #) are not allowed.")

    while masked.rstrip().endswith(";"):
        cut = masked.rstrip()[:-1]
        original, masked = original[:len(cut)], cut
    original, masked = original.strip(), masked.strip()

    if ";" in masked:
        raise ValueError("Only one SQL statement is allowed.")
    if not re.match(r"(select|with)\b", masked, re.IGNORECASE):
        raise ValueError("Only SELECT or WITH ... SELECT queries are allowed.")

    tokens = set(re.findall(r"[a-z_][a-z0-9_$]*", masked.replace("`", " ").lower()))

    found = BLOCKED_KEYWORDS & tokens
    if found:
        raise ValueError(f"Unsafe SQL keyword(s): {', '.join(sorted(found))}")
    if BLOCKED_FUNCTION_RE.search(masked):
        raise ValueError("Unsafe SQL function (SLEEP/BENCHMARK/LOAD_FILE/LOCK).")
    if BLOCKED_SCHEMAS & tokens:
        raise ValueError("System schemas are not accessible.")
    for token in tokens:
        if token in HIDDEN_TABLES or token.startswith(HIDDEN_TABLE_PREFIXES):
            raise ValueError(f"Table '{token}' is not accessible.")
    return original


def _apply_row_cap(sql: str, cap: int) -> str:
    """Make sure the database never sends more than cap+1 rows.

    Appending LIMIT keeps the query's own ORDER BY intact (wrapping it in a
    derived table can silently drop ordering on some servers).
    """
    masked = _mask_literals(sql)
    match = _LIMIT_AT_END_RE.search(masked)
    if match:
        count = int(match.group(2) or match.group(1))
        if count <= cap:
            return sql
    elif not re.search(r"\blimit\b", masked, re.IGNORECASE):
        return f"{sql} LIMIT {cap + 1}"
    return f"SELECT * FROM ({sql}) AS agent_result LIMIT {cap + 1}"


def _json_safe(value):
    """Convert DB values to JSON/msgpack-friendly Python types."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, (bytes, bytearray)):
        try:
            return bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return bytes(value).hex()
    return str(value)


def _dedupe(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    result = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        result.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return result


def _reject_other_databases(sql: str) -> None:
    """Queries stay inside the selected database (switch it in the sidebar instead)."""
    from database.context import current_database, list_databases

    try:
        others = [n for n in list_databases() if n.lower() != current_database().lower()]
    except Exception:  # noqa: BLE001
        return
    masked = _mask_literals(sql).replace("`", "")
    for name in others:
        if re.search(rf"(?<![\w$.]){re.escape(name)}\s*\.", masked, re.IGNORECASE):
            raise ValueError(
                f"Only the selected database ({current_database()}) can be queried. "
                f"'{name}' is another database - choose it in the sidebar to query it.")


def run_select(query: str) -> dict:
    """Validate and run one SELECT. Returns columns, rows (list of lists), row_count, truncated."""
    settings = get_settings()
    safe = validate_read_only_sql(query)
    cap = settings.sql_max_rows
    _reject_other_databases(safe)
    final_sql = _apply_row_cap(safe, cap)

    conn = get_connection("data")
    try:
        cursor = conn.cursor()
        # Defence in depth (ignored by servers that do not support them).
        for guard in (
            "SET SESSION TRANSACTION READ ONLY",
            f"SET SESSION MAX_EXECUTION_TIME={settings.sql_timeout_s * 1000}",
        ):
            try:
                cursor.execute(guard)
            except Exception:
                pass
        cursor.execute(final_sql)
        raw = cursor.fetchall()
        columns = _dedupe([d[0] for d in (cursor.description or [])])
        cursor.close()
    finally:
        conn.close()

    truncated = len(raw) > cap
    rows = [[_json_safe(v) for v in row] for row in raw[:cap]]
    return {"query": safe, "columns": columns, "rows": rows,
            "row_count": len(rows), "truncated": truncated}


# --------------------------------------------------------------------------
# Tools exposed to the SQL agent (plain functions returning dicts)
# --------------------------------------------------------------------------

def inspect_database() -> dict:
    """Return the (cached) database schema as compact text."""
    try:
        get_database_schema()
        return {"success": True, "schema": get_schema_text(full=True)}
    except Exception as exc:
        return {"success": False, "error": f"{type(exc).__name__}: {exc}"}


def execute_sql(query: str) -> dict:
    """Execute one read-only query. Never raises; errors are returned to the agent."""
    try:
        return {"success": True, **run_select(query)}
    except Exception as exc:
        return {"success": False, "query": query,
                "error": f"{type(exc).__name__}: {exc}"}
