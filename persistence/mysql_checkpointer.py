"""LangGraph checkpointer = short-term memory (state of every chat thread).

A new saver connection is opened per turn: that is cheap and avoids stale
connections after MySQL's ``wait_timeout`` (a long-lived saver kept in
Streamlit would die after idle time).  ``setup()`` runs once per process.

Falls back to an in-process saver when CHECKPOINTER=memory or when the
``langgraph-checkpoint-mysql`` package is not installed (memory then only
lasts until the app restarts; chat *history* is still stored in MySQL).
"""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager

from config import get_settings

logger = logging.getLogger(__name__)

_setup_done = False
_setup_lock = threading.Lock()
_memory_saver = None


def _in_memory():
    global _memory_saver
    if _memory_saver is None:
        try:
            from langgraph.checkpoint.memory import InMemorySaver as Saver
        except ImportError:  # older langgraph releases
            from langgraph.checkpoint.memory import MemorySaver as Saver
        _memory_saver = Saver()
    return _memory_saver


@contextmanager
def get_checkpointer():
    """Context manager yielding a LangGraph checkpointer."""
    global _setup_done
    if get_settings().checkpointer == "memory":
        yield _in_memory()
        return

    try:
        from langgraph.checkpoint.mysql.pymysql import PyMySQLSaver
    except ImportError:
        logger.warning("langgraph-checkpoint-mysql is not installed; using in-memory checkpointer.")
        yield _in_memory()
        return

    import pymysql

    cfg = get_settings().app_db
    if cfg.missing():
        raise RuntimeError(f"Missing MySQL settings for checkpointing: {', '.join(cfg.missing())}")
    # Connect with plain values (no URI): passwords containing @ # % + or spaces
    # would otherwise need exact URL-encoding that the saver may not decode.
    conn = pymysql.connect(host=cfg.host, port=cfg.port, user=cfg.user, password=cfg.password,
                           database=cfg.database, autocommit=True, charset="utf8mb4")
    try:
        saver = PyMySQLSaver(conn)
        if not _setup_done:
            with _setup_lock:
                if not _setup_done:
                    saver.setup()
                    _setup_done = True
        yield saver
    finally:
        conn.close()


def delete_thread_state(thread_id: str) -> None:
    """Remove a chat's checkpoints (best effort)."""
    try:
        with get_checkpointer() as saver:
            remover = getattr(saver, "delete_thread", None)
            if remover:
                remover(thread_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not delete checkpoints for %s: %s", thread_id, exc)
