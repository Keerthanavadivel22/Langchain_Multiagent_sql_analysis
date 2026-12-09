"""Tiny helpers around the ``app`` connection pool.

All application SQL goes through fetch_all / fetch_one / execute so the
persistence modules stay short (and easy to test).
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from database.connection import get_connection

_SCHEMA_FILE = Path(__file__).with_name("schema.sql")
_schema_ready = False
_schema_lock = threading.Lock()


def utcnow() -> datetime:
    """Naive UTC timestamp (what DATETIME columns store)."""
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


@contextmanager
def _cursor(dictionary: bool = True):
    conn = get_connection("app")
    cursor = conn.cursor(dictionary=dictionary)
    try:
        yield conn, cursor
    finally:
        try:
            cursor.close()
        finally:
            conn.close()


def fetch_all(sql: str, params: tuple = ()) -> list[dict]:
    with _cursor() as (_, cursor):
        cursor.execute(sql, params)
        return list(cursor.fetchall())


def fetch_one(sql: str, params: tuple = ()) -> dict | None:
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> tuple[int, int | None]:
    """Run a write statement. Returns (rowcount, lastrowid)."""
    with _cursor(dictionary=False) as (conn, cursor):
        try:
            cursor.execute(sql, params)
            conn.commit()
            return cursor.rowcount, cursor.lastrowid
        except Exception:
            conn.rollback()
            raise


def ensure_schema() -> None:
    """Create the application tables once per process."""
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock:
        if _schema_ready:
            return
        text = "\n".join(line for line in _SCHEMA_FILE.read_text(encoding="utf-8").splitlines()
                         if not line.strip().startswith("--"))
        statements = [part.strip() for part in text.split(";") if part.strip()]
        for statement in statements:
            execute(statement)
        _schema_ready = True
