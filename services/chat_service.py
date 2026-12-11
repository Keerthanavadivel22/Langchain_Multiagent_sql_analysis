"""Application service: runs one chat turn end to end.

Used by both the Streamlit app and the CLI so they behave identically:
  1. saves the user's message to MySQL (chat history)
  2. runs the LangGraph workflow with the thread's checkpointer (short-term memory)
  3. saves the assistant's answer + artifacts (SQL, rows, chart) to MySQL
"""
from __future__ import annotations

import logging
import time
from typing import Iterator

from langchain_core.messages import HumanMessage

from agent.graph import build_graph
from models.ollama_models import LLMError
from persistence import chats
from persistence.mysql_checkpointer import delete_thread_state, get_checkpointer

logger = logging.getLogger(__name__)

NODE_LABELS = {
    "supervisor": "Planning",
    "sql": "Querying the database",
    "analyst": "Analysing the results",
    "visualization": "Building the chart",
    "finalizer": "Writing the answer",
}


def build_artifacts(final: dict, elapsed: float) -> dict:
    """Everything the UI needs to re-draw this answer later (stored with the message)."""
    plan = final.get("plan") or []
    artifacts: dict = {"plan": plan, "elapsed_s": round(elapsed, 1)}

    if "sql" in plan and final.get("sql_success") and final.get("sql_datasets"):
        artifacts["datasets"] = final["sql_datasets"]
        artifacts["sql_query"] = final.get("sql_query", "")
    if final.get("reused_data"):
        artifacts["reused_data"] = True

    spec = final.get("chart_spec")
    if spec:
        artifacts["chart"] = {**spec, "url": final.get("chart_url", ""), "id": final.get("chart_id", "")}
    if final.get("data_database"):
        artifacts["database"] = final["data_database"]
    if final.get("saved_memories"):
        artifacts["saved_memories"] = final["saved_memories"]
    if final.get("errors"):
        artifacts["warnings"] = final["errors"]
    return artifacts


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, LLMError):
        return f"⚠️ {exc}"
    name = type(exc).__name__
    if "mysql" in type(exc).__module__.lower() or name in {"OperationalError", "InterfaceError", "PoolError"}:
        return f"⚠️ Database error: {exc}"
    return f"⚠️ Something went wrong ({name}): {exc}"


def stream_turn(user_id: int, thread_id: str, question: str, *,
                publish_charts: bool = True, include_table: bool = False,
                database: str | None = None) -> Iterator[dict]:
    """Run one turn. Yields {"type": "progress", ...} events, then one {"type": "result", ...}.

    The result contains: answer, artifacts, message_id, error (str or "").
    """
    started = time.perf_counter()
    chats.add_message(thread_id, "user", question)

    config = {"configurable": {
        "thread_id": thread_id, "user_id": user_id,
        "publish_charts": publish_charts, "include_table": include_table,
        "database": database,
    }}
    final: dict = {}
    error = ""

    try:
        with get_checkpointer() as checkpointer:
            graph = build_graph(checkpointer)
            yield {"type": "progress", "node": "start", "label": NODE_LABELS["supervisor"]}
            stream = graph.stream(
                {"messages": [HumanMessage(content=question)], "user_request": question},
                config, stream_mode="updates",
            )
            for chunk in stream:
                for node, update in chunk.items():
                    if not isinstance(update, dict):
                        continue
                    final.update({k: v for k, v in update.items() if k != "messages"})
                    plan, index = final.get("plan") or [], final.get("step_index", 0)
                    upcoming = plan[index] if node != "finalizer" and index < len(plan) else "finalizer"
                    yield {"type": "progress", "node": node,
                           "done": NODE_LABELS.get(node, node),
                           "label": NODE_LABELS.get(upcoming, upcoming) if node != "finalizer" else "Done"}
        answer = final.get("final_answer") or "No response was generated."
        artifacts = build_artifacts(final, time.perf_counter() - started)
    except Exception as exc:  # noqa: BLE001 - always answer the user, never crash the UI
        logger.exception("Chat turn failed")
        error = str(exc)
        answer = friendly_error(exc)
        artifacts = {"failed": True, "elapsed_s": round(time.perf_counter() - started, 1)}

    message_id = chats.add_message(thread_id, "assistant", answer, artifacts)
    chats.touch_thread(thread_id)
    yield {"type": "result", "answer": answer, "artifacts": artifacts,
           "message_id": message_id, "error": error}


def run_turn(user_id: int, thread_id: str, question: str, **kwargs) -> dict:
    """Blocking variant: returns the final result event."""
    result: dict = {}
    for event in stream_turn(user_id, thread_id, question, **kwargs):
        if event["type"] == "result":
            result = event
    return result


def delete_chat(user_id: int, thread_id: str) -> bool:
    """Delete a chat's messages and its LangGraph checkpoints."""
    deleted = chats.delete_thread(user_id, thread_id)
    if deleted:
        delete_thread_state(thread_id)
    return deleted
