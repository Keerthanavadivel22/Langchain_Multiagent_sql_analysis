"""Which business database the current turn queries.

The choice is made per chat turn (sidebar selector), so it is carried in a
context variable instead of a global: two users on the same Streamlit server
can query different databases at the same time without affecting each other.
"""
from __future__ import annotations

import threading
import time
from contextvars import ContextVar

from config import get_settings

SYSTEM_SCHEMAS = {"information_schema", "mysql", "performance_schema", "sys"}

_current: ContextVar[str | None] = ContextVar("sqa_current_database", default=None)
_list_cache: dict = {"at": 0.0, "names": []}
_lock = threading.Lock()


def default_database() -> str:
    return get_settings().data_db.database


def current_database() -> str:
    return _current.get() or default_database()


def set_database(name: str | None) -> None:
    _current.set(name or None)


def bind_database(state, config=None) -> None:
    """Call at the start of any graph node that touches the business database.

    The supervisor stores the chosen database in the graph state, which every
    node receives, so this does not depend on LangGraph injecting ``config``.
    """
    name = (state or {}).get("data_database")
    if not name:
        cfg = (config.get("configurable") if isinstance(config, dict) else None) or {}
        name = cfg.get("database")
    set_database(name)


def list_databases(force: bool = False) -> list[str]:
    """Databases the account can see (system schemas and hidden ones removed).

    ``DATA_DB_ALLOWED`` (comma separated) narrows the list further.
    """
    from database.connection import get_connection

    with _lock:
        if not force and _list_cache["names"] and time.time() - _list_cache["at"] < 60:
            return list(_list_cache["names"])
    token = _current.set(None)           # always list through the default connection
    try:
        conn = get_connection("data")
        try:
            cursor = conn.cursor()
            cursor.execute("SHOW DATABASES")
            names = [row[0] for row in cursor.fetchall()]
            cursor.close()
        finally:
            conn.close()
    finally:
        _current.reset(token)

    allowed = get_settings().allowed_databases
    names = [n for n in names if n.lower() not in SYSTEM_SCHEMAS]
    if allowed:
        names = [n for n in names if n.lower() in allowed]
    default = default_database()
    if default and default not in names:
        names.insert(0, default)
    names.sort(key=lambda n: (n != default, n.lower()))
    with _lock:
        _list_cache["names"], _list_cache["at"] = names, time.time()
    return list(names)


def resolve_database(name: str | None) -> str:
    """Only databases from list_databases() are accepted; anything else -> default."""
    if not name:
        return default_database()
    try:
        names = list_databases()
    except Exception:  # noqa: BLE001 - listing failed: stay on the configured database
        return default_database()
    for candidate in names:
        if candidate.lower() == name.lower():
            return candidate
    return default_database()
