"""Database schema introspection (cached, compact).

The original implementation ran 1 + 3N queries per call and returned
indented JSON.  This version runs 2 queries, caches the result and renders a
compact one-line-per-table format that costs far fewer prompt tokens.
"""
from __future__ import annotations

import threading
import time

from config import HIDDEN_TABLE_PREFIXES, HIDDEN_TABLES, get_settings
from database.connection import get_connection
from database.context import current_database

_COLUMNS_SQL = """
    SELECT c.TABLE_NAME AS table_name, c.COLUMN_NAME AS column_name,
           c.COLUMN_TYPE AS column_type, c.IS_NULLABLE AS is_nullable,
           c.COLUMN_KEY AS column_key
    FROM INFORMATION_SCHEMA.COLUMNS c
    JOIN INFORMATION_SCHEMA.TABLES t
      ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME
    WHERE c.TABLE_SCHEMA = DATABASE() AND t.TABLE_TYPE = 'BASE TABLE'
    ORDER BY c.TABLE_NAME, c.ORDINAL_POSITION
"""

_FKS_SQL = """
    SELECT TABLE_NAME AS table_name, COLUMN_NAME AS column_name,
           REFERENCED_TABLE_NAME AS ref_table, REFERENCED_COLUMN_NAME AS ref_column
    FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
    WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL
    ORDER BY TABLE_NAME, ORDINAL_POSITION
"""

_cache: dict[str, dict] = {}
_lock = threading.Lock()


def is_hidden_table(name: str) -> bool:
    lowered = name.lower()
    return lowered in HIDDEN_TABLES or lowered.startswith(HIDDEN_TABLE_PREFIXES)


def _fetch(sql: str) -> list[dict]:
    conn = get_connection("data")
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(sql)
        rows = cursor.fetchall()
        cursor.close()
        return rows  # type: ignore[return-value]
    finally:
        conn.close()


def _load_schema() -> dict:
    schema: dict[str, dict] = {}
    for row in _fetch(_COLUMNS_SQL):
        table = row["table_name"]
        if is_hidden_table(table):
            continue
        entry = schema.setdefault(
            table, {"columns": [], "primary_keys": [], "foreign_keys": []}
        )
        entry["columns"].append({
            "name": row["column_name"],
            "type": row["column_type"],
            "nullable": row["is_nullable"] == "YES",
            "key": row["column_key"],
        })
        if row["column_key"] == "PRI":
            entry["primary_keys"].append(row["column_name"])

    for row in _fetch(_FKS_SQL):
        entry = schema.get(row["table_name"])
        if entry is not None and not is_hidden_table(row["ref_table"]):
            entry["foreign_keys"].append({
                "column": row["column_name"],
                "references_table": row["ref_table"],
                "references_column": row["ref_column"],
            })
    return schema


def get_database_schema(force: bool = False) -> dict:
    """Return {table: {columns, primary_keys, foreign_keys}} (cached)."""
    ttl = get_settings().schema_ttl_s
    key = current_database()
    with _lock:
        entry = _cache.get(key)
        fresh = entry is not None and (time.time() - entry["at"]) < ttl
        if force or not fresh:
            entry = _cache[key] = {"schema": _load_schema(), "at": time.time()}
        return entry["schema"]


def clear_schema_cache() -> None:
    with _lock:
        _cache.clear()


def format_schema(schema: dict, with_types: bool = True) -> str:
    """One line per table:  orders(order_id INT PK, customer_id INT FK->customers.customer_id)"""
    lines = []
    for table, info in schema.items():
        fks = {fk["column"]: f"{fk['references_table']}.{fk['references_column']}"
               for fk in info["foreign_keys"]}
        parts = []
        for col in info["columns"]:
            text = col["name"]
            if with_types:
                text += f" {col['type']}"
            if col["name"] in info["primary_keys"]:
                text += " PK"
            if col["name"] in fks:
                text += f" FK->{fks[col['name']]}"
            parts.append(text)
        lines.append(f"{table}({', '.join(parts)})")
    return "\n".join(lines)


def get_schema_text(max_chars: int | None = None, full: bool = False) -> str:
    """Schema text for prompts, degrading gracefully for very large databases."""
    schema = get_database_schema()
    if not schema:
        return "(no tables found)"
    limit = max_chars or get_settings().schema_prompt_max_chars
    text = format_schema(schema, with_types=True)
    if full or len(text) <= limit:
        return text
    text = format_schema(schema, with_types=False)
    if len(text) <= limit:
        return text
    return text[:limit].rsplit("\n", 1)[0] + "\n... (schema truncated)"
