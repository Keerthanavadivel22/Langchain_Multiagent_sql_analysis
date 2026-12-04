"""Conversation-history storage using the project's mysql.connector driver."""
import json
from typing import Any, Optional

from database.connection import get_connection


def ensure_history_table() -> None:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_conversation_history (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                thread_id VARCHAR(191) NOT NULL,
                role VARCHAR(32) NOT NULL,
                content LONGTEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_history_thread_created (thread_id, created_at, id)
            ) ENGINE=InnoDB
            """
        )
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def save_message(thread_id: str, role: str, content: Any) -> None:
    if not thread_id:
        raise ValueError("thread_id is required")
    if role not in {"user", "assistant", "system", "tool"}:
        raise ValueError(f"Unsupported role: {role}")

    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False, default=str)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO agent_conversation_history (thread_id, role, content)
            VALUES (%s, %s, %s)
            """,
            (thread_id, role, content),
        )
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def get_history(thread_id: str, limit: int = 50) -> list[dict]:
    if limit < 1:
        raise ValueError("limit must be >= 1")

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT role, content, created_at
            FROM agent_conversation_history
            WHERE thread_id = %s
            ORDER BY id DESC
            LIMIT %s
            """,
            (thread_id, limit),
        )
        rows = cursor.fetchall()
        rows.reverse()
        return rows # type: ignore
    finally:
        cursor.close()
        conn.close()


def delete_history(thread_id: str) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "DELETE FROM agent_conversation_history WHERE thread_id = %s",
            (thread_id,),
        )
        deleted = cursor.rowcount
        conn.commit()
        return deleted
    finally:
        cursor.close()
        conn.close()
