"""Command-line interface (the Streamlit app is `streamlit run app.py`).

    python main.py                 # new chat
    python main.py --thread <id>   # continue a saved chat
    python main.py -v              # show agent logs

Commands: /new  /history  /memory  /remember <text>  /exit
Uses the same memory and storage as the web app (single local user).
"""
from __future__ import annotations

import argparse
import logging

from persistence import chats, db, long_term_memory, users
from services.chat_service import NODE_LABELS, stream_turn


def _print_result(result: dict) -> None:
    print(f"\nAssistant:\n{result['answer']}")
    art = result.get("artifacts") or {}
    if art.get("sql_query"):
        print(f"\nSQL: {art['sql_query']}")
    chart = art.get("chart") or {}
    if chart.get("url"):
        print(f"Chart: {chart['url']}")
    elif chart.get("note"):
        print(f"Chart: {chart['note']}")
    for warning in art.get("warnings", []):
        print(f"Warning: {warning}")
    if art.get("elapsed_s") is not None:
        print(f"({art['elapsed_s']}s)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Multi-Agent SQL Data Analyst")
    parser.add_argument("--thread", help="continue an existing chat id")
    parser.add_argument("-v", "--verbose", action="store_true", help="log agent steps")
    args = parser.parse_args()
    from config import setup_logging
    if args.verbose:
        setup_logging()
    else:
        logging.basicConfig(level=logging.WARNING)

    db.ensure_schema()
    user = users.get_or_create_local_user()
    thread = chats.get_thread(user["id"], args.thread) if args.thread else None
    thread_id = thread["thread_id"] if thread else None

    print("Autonomous Multi-Agent SQL Data Analyst")
    print("Commands: /new  /history  /memory  /remember <text>  /exit")
    if thread:
        print(f"Continuing chat: {thread['title']}")

    while True:
        try:
            text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break
        if not text:
            continue
        command = text.lower()

        if command in {"/exit", "exit", "quit"}:
            print("Goodbye!")
            break
        if command == "/new":
            thread_id = None
            print("Started a new chat.")
            continue
        if command == "/history":
            for item in chats.list_threads(user["id"], limit=20):
                print(f"  {item['thread_id']}  {item['title']}")
            continue
        if command == "/memory":
            for item in long_term_memory.list_memories(user["id"]):
                print(f"  - {item['content']}")
            continue
        if command.startswith("/remember "):
            long_term_memory.put(user["id"], text[len("/remember "):])
            print("Saved.")
            continue

        if thread_id is None:
            thread_id = chats.create_thread(user["id"], text)["thread_id"]
            print(f"(chat id: {thread_id})")

        for event in stream_turn(user["id"], thread_id, text, include_table=True):
            if event["type"] == "progress" and args.verbose:
                print(f"  … {event['label']}")
            elif event["type"] == "result":
                _print_result(event)


if __name__ == "__main__":
    main()
