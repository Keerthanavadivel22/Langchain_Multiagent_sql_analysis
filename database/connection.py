import os

import mysql.connector
from dotenv import load_dotenv

load_dotenv()


def get_connection():
    """Create a new MySQL connection using settings from .env."""
    required = ["DB_USER", "DB_PASSWORD", "DB_NAME"]
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError(
            f"Missing environment variables: {', '.join(missing)}. "
            "Copy .env.example to .env and configure it."
        )

    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        connection_timeout=10,
    )


def test_connection():
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT DATABASE(), VERSION()")
        database, version = cursor.fetchone() # type: ignore
        cursor.close()
        return {
            "status": "success",
            "database": database,
            "mysql_version": version,
        }
    finally:
        if conn is not None and conn.is_connected():
            conn.close()
