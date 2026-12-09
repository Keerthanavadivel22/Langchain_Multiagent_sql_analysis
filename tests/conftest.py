"""Shared fixtures: an in-memory SQLite stand-in for the MySQL app database,
so persistence code can be tested without a server."""
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_DDL = [
    """CREATE TABLE sqa_users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
       password_hash TEXT NOT NULL, created_at TEXT NOT NULL, last_login_at TEXT)""",
    """CREATE TABLE sqa_threads (thread_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT NOT NULL,
       created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE sqa_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL,
       role TEXT NOT NULL, content TEXT NOT NULL, artifacts TEXT, created_at TEXT NOT NULL)""",
    """CREATE TABLE sqa_memories (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
       namespace TEXT NOT NULL, mem_key TEXT NOT NULL, content TEXT NOT NULL,
       created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(user_id, namespace, mem_key))""",
]


@pytest.fixture
def sqlite_db(monkeypatch):
    from persistence import db

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    for statement in _DDL:
        conn.execute(statement)

    def prep(sql, params):
        return (re.sub(r"%s", "?", sql),
                tuple(p.isoformat(sep=" ") if isinstance(p, datetime) else p for p in params))

    def fetch_all(sql, params=()):
        sql, params = prep(sql, params)
        return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def fetch_one(sql, params=()):
        rows = fetch_all(sql, params)
        return rows[0] if rows else None

    def execute(sql, params=()):
        sql, params = prep(sql, params)
        cursor = conn.execute(sql, params)
        conn.commit()
        return cursor.rowcount, cursor.lastrowid

    monkeypatch.setattr(db, "fetch_all", fetch_all)
    monkeypatch.setattr(db, "fetch_one", fetch_one)
    monkeypatch.setattr(db, "execute", execute)
    return conn
