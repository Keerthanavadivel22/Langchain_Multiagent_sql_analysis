from database.connection import get_connection


def ensure_history_table():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS agent_conversation_history (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                thread_id VARCHAR(191) NOT NULL,
                role VARCHAR(20) NOT NULL,
                content LONGTEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_thread_created (thread_id, created_at, id)
            ) ENGINE=InnoDB
        """)
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def save_message(thread_id: str, role: str, content: str):
    if role not in {"user", "assistant", "system", "tool"}:
        raise ValueError("Unsupported message role")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO agent_conversation_history (thread_id, role, content) VALUES (%s, %s, %s)",
            (thread_id, role, str(content)),
        )
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def get_history(thread_id: str, limit: int = 50):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """SELECT role, content, created_at
               FROM agent_conversation_history
               WHERE thread_id=%s ORDER BY id DESC LIMIT %s""",
            (thread_id, limit),
        )
        rows = cursor.fetchall()
        return list(reversed(rows))
    finally:
        cursor.close()
        conn.close()
