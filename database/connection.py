"""MySQL connection pools.

Two independent pools are kept:
  * ``data`` - the business database the SQL agent queries (read-only use)
  * ``app``  - users, chats, long-term memory and LangGraph checkpoints

Pooling avoids a new TCP/auth handshake for every call.
"""
from __future__ import annotations

import re
import threading
from typing import Any

from config import get_settings

_POOLS: dict[str, Any] = {}
_LOCK = threading.Lock()


def _db_config(pool: str):
    settings = get_settings()
    return settings.data_db if pool == "data" else settings.app_db


def get_connection(pool: str = "data"):
    """Return a pooled connection. Call ``.close()`` to give it back."""
    cfg = _db_config(pool)
    database = cfg.database
    pool_key = pool
    if pool == "data":                      # the chosen business database (per turn)
        from database.context import current_database

        database = current_database()
        pool_key = f"data:{database}"
    missing = cfg.missing()
    if missing:
        prefix = "DB" if pool == "data" else "APP_DB (or DB)"
        raise RuntimeError(
            f"Missing MySQL setting(s) for the '{pool}' connection: "
            f"{', '.join(missing)}. Set {prefix}_USER / _PASSWORD / _NAME in .env "
            "(copy .env.example)."
        )

    with _LOCK:
        db_pool = _POOLS.get(pool_key)
        if db_pool is None:
            from mysql.connector import pooling  # lazy: only needed at runtime

            db_pool = pooling.MySQLConnectionPool(
                pool_name="sqa_" + re.sub(r"[^A-Za-z0-9_]", "_", pool_key)[:40],
                pool_size=get_settings().db_pool_size,
                pool_reset_session=True,
                host=cfg.host,
                port=cfg.port,
                user=cfg.user,
                password=cfg.password,
                database=database,
                connection_timeout=10,
                charset="utf8mb4",
            )
            _POOLS[pool_key] = db_pool

    conn = db_pool.get_connection()
    try:  # revive connections that sat idle past MySQL's wait_timeout
        conn.ping(reconnect=True, attempts=2, delay=0)
    except Exception:
        pass
    return conn


def test_connection(pool: str = "data") -> dict:
    conn = get_connection(pool)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT DATABASE(), VERSION()")
        database, version = cursor.fetchone()  # type: ignore[misc]
        cursor.close()
        return {"status": "success", "database": database, "mysql_version": version}
    finally:
        conn.close()
