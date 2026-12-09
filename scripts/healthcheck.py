"""Verify the whole setup before starting the app:

    python scripts/healthcheck.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import get_settings  # noqa: E402

OK, WARN, FAIL = "[ OK ]", "[WARN]", "[FAIL]"
_WRITE_RE = re.compile(r"\b(ALL PRIVILEGES|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE)\b", re.I)


def check_data_db() -> None:
    from database.connection import get_connection, test_connection
    from database.schema import get_database_schema
    info = test_connection("data")
    print(OK, f"Business DB '{info['database']}' (MySQL {info['mysql_version']})")
    schema = get_database_schema(force=True)
    print(OK, f"{len(schema)} visible table(s): {', '.join(list(schema)[:8])}"
          + (" ..." if len(schema) > 8 else ""))

    conn = get_connection("data")
    try:
        cur = conn.cursor()
        cur.execute("SHOW GRANTS FOR CURRENT_USER()")
        grants = [row[0] for row in cur.fetchall()]
        cur.close()
    finally:
        conn.close()
    if any(_WRITE_RE.search(g) for g in grants):
        print(WARN, "The business-DB account has write privileges. Use a SELECT-only account "
                    "(GRANT SELECT ON yourdb.* TO ...) for DB_USER.")
    else:
        print(OK, "Business-DB account looks read-only.")


def check_app_db() -> None:
    from database.connection import test_connection
    from persistence import chats, db, long_term_memory, users
    info = test_connection("app")
    print(OK, f"App storage DB '{info['database']}'")
    db.ensure_schema()
    print(OK, "Application tables exist (sqa_users, sqa_threads, sqa_messages, sqa_memories).")
    # round trip with a throw-away user
    user = users.register(f"healthcheck_{id(info) % 100000}", "healthcheck-pass")
    thread = chats.create_thread(user["id"], "healthcheck")
    chats.add_message(thread["thread_id"], "user", "ping")
    long_term_memory.put(user["id"], "healthcheck note")
    assert chats.get_messages(user["id"], thread["thread_id"])
    chats.delete_thread(user["id"], thread["thread_id"])
    long_term_memory.clear(user["id"])
    db.execute("DELETE FROM sqa_users WHERE id = %s", (user["id"],))
    print(OK, "Write/read round trip for users, chats and memory.")


def check_checkpointer() -> None:
    from persistence.mysql_checkpointer import get_checkpointer
    with get_checkpointer() as saver:
        print(OK, f"LangGraph checkpointer ready ({type(saver).__name__}).")
        if "Memory" in type(saver).__name__ or get_settings().checkpointer == "memory":
            print(WARN, "Using the in-memory checkpointer: chat memory is lost on restart. "
                        "Install langgraph-checkpoint-mysql[pymysql] and set CHECKPOINTER=mysql.")


def check_ollama() -> None:
    from models.ollama_models import check_ollama as probe
    result = probe()
    if result["ok"]:
        print(OK, "Ollama is running and the models are installed.")
    else:
        print(FAIL, result["error"], "-> run:", " && ".join(f"ollama pull {m}" for m in result["missing"]))
        raise RuntimeError("Ollama is not ready")


def check_datawrapper() -> None:
    if get_settings().datawrapper_token:
        print(OK, "DATAWRAPPER_API_TOKEN is set.")
    else:
        print(WARN, "DATAWRAPPER_API_TOKEN not set: charts will be drawn locally instead.")


def main() -> int:
    failures = 0
    for name, check in (("Business database", check_data_db), ("App storage", check_app_db),
                        ("Checkpointer", check_checkpointer), ("Ollama", check_ollama),
                        ("Datawrapper", check_datawrapper)):
        print(f"\n== {name}")
        try:
            check()
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(FAIL, f"{type(exc).__name__}: {exc}")
    print("\nAll checks passed." if not failures else f"\n{failures} check(s) failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
