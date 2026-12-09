"""Chat threads and messages (the readable conversation history).

LangGraph's checkpointer stores *graph state*; this module stores what the
user sees: messages plus their artifacts (SQL, result rows, chart, insights),
so a chat can be re-opened later exactly as it was.

Every function that takes ``user_id`` enforces ownership.
"""
from __future__ import annotations

import json
import uuid

from persistence import db

TITLE_MAX = 60


def _clean_title(title: str) -> str:
    title = " ".join((title or "").split())
    return (title[:TITLE_MAX - 1] + "…") if len(title) > TITLE_MAX else (title or "New chat")


def create_thread(user_id: int, title: str = "New chat") -> dict:
    thread_id, now = str(uuid.uuid4()), db.utcnow()
    title = _clean_title(title)
    db.execute(
        "INSERT INTO sqa_threads (thread_id, user_id, title, created_at, updated_at) "
        "VALUES (%s, %s, %s, %s, %s)",
        (thread_id, user_id, title, now, now),
    )
    return {"thread_id": thread_id, "title": title, "updated_at": now}


def list_threads(user_id: int, limit: int = 100) -> list[dict]:
    return db.fetch_all(
        "SELECT thread_id, title, created_at, updated_at FROM sqa_threads "
        "WHERE user_id = %s ORDER BY updated_at DESC LIMIT %s",
        (user_id, int(limit)),
    )


def get_thread(user_id: int, thread_id: str) -> dict | None:
    return db.fetch_one(
        "SELECT thread_id, title, created_at, updated_at FROM sqa_threads "
        "WHERE thread_id = %s AND user_id = %s",
        (thread_id, user_id),
    )


def rename_thread(user_id: int, thread_id: str, title: str) -> bool:
    rowcount, _ = db.execute(
        "UPDATE sqa_threads SET title = %s WHERE thread_id = %s AND user_id = %s",
        (_clean_title(title), thread_id, user_id),
    )
    return rowcount > 0


def delete_thread(user_id: int, thread_id: str) -> bool:
    if not get_thread(user_id, thread_id):
        return False
    db.execute("DELETE FROM sqa_messages WHERE thread_id = %s", (thread_id,))
    db.execute("DELETE FROM sqa_threads WHERE thread_id = %s AND user_id = %s", (thread_id, user_id))
    return True


def touch_thread(thread_id: str) -> None:
    db.execute("UPDATE sqa_threads SET updated_at = %s WHERE thread_id = %s",
               (db.utcnow(), thread_id))


def add_message(thread_id: str, role: str, content: str, artifacts: dict | None = None) -> int:
    if role not in {"user", "assistant", "system"}:
        raise ValueError(f"Unsupported role: {role}")
    payload = json.dumps(artifacts, ensure_ascii=False, default=str) if artifacts else None
    _, message_id = db.execute(
        "INSERT INTO sqa_messages (thread_id, role, content, artifacts, created_at) "
        "VALUES (%s, %s, %s, %s, %s)",
        (thread_id, role, content, payload, db.utcnow()),
    )
    return int(message_id or 0)


def get_messages(user_id: int, thread_id: str) -> list[dict]:
    rows = db.fetch_all(
        "SELECT m.id, m.role, m.content, m.artifacts, m.created_at "
        "FROM sqa_messages m JOIN sqa_threads t ON t.thread_id = m.thread_id "
        "WHERE m.thread_id = %s AND t.user_id = %s ORDER BY m.id",
        (thread_id, user_id),
    )
    for row in rows:
        raw = row.get("artifacts")
        try:
            row["artifacts"] = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            row["artifacts"] = {}
    return rows


def export_markdown(title: str, messages: list[dict]) -> str:
    """Plain-text export of a conversation (answers + the SQL that produced them)."""
    lines = [f"# {title}", ""]
    for msg in messages:
        who = "You" if msg["role"] == "user" else "Assistant"
        lines += [f"**{who}:**", "", msg["content"], ""]
        art = msg.get("artifacts") or {}
        if art.get("sql_query"):
            lines += ["```sql", art["sql_query"], "```", ""]
        chart = art.get("chart") or {}
        if chart.get("url"):
            lines += [f"Chart: {chart['url']}", ""]
    return "\n".join(lines)
