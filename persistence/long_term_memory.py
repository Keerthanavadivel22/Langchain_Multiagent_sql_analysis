"""Long-term (cross-chat) memory, per user.

Modelled on LangGraph's ``Store``: items live under a (user, namespace) and
have a key, so the same fact is never stored twice.  Short-term memory (the
conversation inside one chat) is handled by the LangGraph checkpointer.

Facts are added when the user says "remember that ..." (or states a clear
preference), or by hand in the Streamlit sidebar - no extra model call.
"""
from __future__ import annotations

import hashlib
import re

from persistence import db

DEFAULT_NAMESPACE = "profile"
MAX_ITEM_CHARS = 300
_WORD_RE = re.compile(r"[a-z0-9]{3,}")


def _key(content: str) -> str:
    return hashlib.sha1(content.strip().lower().encode("utf-8")).hexdigest()[:32]


def put(user_id: int, content: str, namespace: str = DEFAULT_NAMESPACE) -> str:
    """Store (or refresh) a memory. Returns its key."""
    content = " ".join((content or "").split())[:MAX_ITEM_CHARS]
    if not content:
        raise ValueError("Memory text cannot be empty.")
    key, now = _key(content), db.utcnow()
    existing = db.fetch_one(
        "SELECT id FROM sqa_memories WHERE user_id = %s AND namespace = %s AND mem_key = %s",
        (user_id, namespace, key),
    )
    if existing:
        db.execute("UPDATE sqa_memories SET updated_at = %s WHERE id = %s", (now, existing["id"]))
    else:
        db.execute(
            "INSERT INTO sqa_memories (user_id, namespace, mem_key, content, created_at, updated_at) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (user_id, namespace, key, content, now, now),
        )
    return key


def list_memories(user_id: int, namespace: str | None = None, limit: int = 100) -> list[dict]:
    if namespace:
        return db.fetch_all(
            "SELECT id, namespace, content, updated_at FROM sqa_memories "
            "WHERE user_id = %s AND namespace = %s ORDER BY updated_at DESC LIMIT %s",
            (user_id, namespace, int(limit)),
        )
    return db.fetch_all(
        "SELECT id, namespace, content, updated_at FROM sqa_memories "
        "WHERE user_id = %s ORDER BY updated_at DESC LIMIT %s",
        (user_id, int(limit)),
    )


def delete(user_id: int, memory_id: int) -> bool:
    rowcount, _ = db.execute(
        "DELETE FROM sqa_memories WHERE id = %s AND user_id = %s", (memory_id, user_id)
    )
    return rowcount > 0


def clear(user_id: int) -> int:
    rowcount, _ = db.execute("DELETE FROM sqa_memories WHERE user_id = %s", (user_id,))
    return rowcount


def search(user_id: int, query: str, limit: int = 8) -> list[dict]:
    """Keyword-overlap ranking (newest first on ties). Cheap and dependency-free."""
    items = list_memories(user_id, limit=200)
    words = set(_WORD_RE.findall((query or "").lower()))

    def score(item: dict) -> int:
        return len(words & set(_WORD_RE.findall(item["content"].lower())))

    ranked = sorted(items, key=score, reverse=True)  # stable: keeps recency order on ties
    return ranked[:limit]


def render_for_prompt(user_id: int, query: str = "", limit: int = 8, max_chars: int = 900) -> str:
    """Bullet list injected into prompts. Includes everything while the list is short."""
    items = list_memories(user_id, limit=200)
    if len(items) > limit:
        items = search(user_id, query, limit=limit)
    lines, used = [], 0
    for item in items:
        line = f"- {item['content']}"
        if used + len(line) > max_chars:
            break
        lines.append(line)
        used += len(line)
    return "\n".join(lines)
