"""Final response node.

FINALIZER_MODE=auto (default) builds data answers directly from the verified
SQL result and the analyst's text - no extra model call and no risk of the
model rewriting numbers.  The model is used for conversational messages, and
for every answer when FINALIZER_MODE=llm.
"""
from __future__ import annotations

import logging

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from agent.context import configurable, current_datasets, recent_dialogue
from agent.state import AgentState
from config import get_settings
from database.context import bind_database
from models import ollama_models
from prompts.finalizer_prompt import CHAT_SYSTEM_PROMPT, FINALIZER_SYSTEM_PROMPT
from tools.data_facts import dataset_preview, markdown_table

logger = logging.getLogger(__name__)


def _chat_answer(state: AgentState, settings) -> str:
    saved = state.get("saved_memories") or []
    if saved:
        return ("✅ Noted - I'll remember this across all your chats:\n"
                + "\n".join(f"- {fact}" for fact in saved))
    parts = []
    dialogue = recent_dialogue(state.get("messages", []), settings.history_turns)
    if dialogue:
        parts.append(f"CONVERSATION:\n{dialogue}")
    if state.get("user_context"):
        parts.append(f"USER NOTES:\n{state['user_context']}")
    parts.append(f"USER MESSAGE: {state.get('user_request', '')}")
    try:
        return ollama_models.invoke("finalizer", [
            SystemMessage(content=CHAT_SYSTEM_PROMPT), HumanMessage(content="\n\n".join(parts))])
    except Exception as exc:  # noqa: BLE001
        return f"I couldn't reach the language model right now. {exc}"


def _schema_answer() -> str:
    from database.context import current_database
    from database.schema import get_database_schema

    schema = get_database_schema()
    if not schema:
        return f"No tables were found in the database `{current_database()}`."
    lines = [f"The database `{current_database()}` has **{len(schema)} table{'s' if len(schema) != 1 else ''}**:", ""]
    for table, info in schema.items():
        pks = set(info["primary_keys"])
        cols = ", ".join(f"{c['name']}{' 🔑' if c['name'] in pks else ''}" for c in info["columns"])
        lines.append(f"- **{table}**: {cols}")
    for table, info in schema.items():
        for fk in info["foreign_keys"]:
            lines.append(f"- _Relationship:_ {table}.{fk['column']} → {fk['references_table']}.{fk['references_column']}")
    return "\n".join(lines)


def _failure_answer(state: AgentState) -> str:
    return ("I couldn't retrieve that data.\n\n"
            f"**Reason:** {state.get('sql_error') or 'Unknown error.'}\n\n"
            "Try rephrasing the question, or check that the database and Ollama are running.")


def _template_answer(state: AgentState, dataset: dict, include_table: bool, preview_rows: int) -> str:
    rows = dataset.get("row_count", len(dataset.get("rows", [])))
    lines = []
    if state.get("reused_data"):
        lines.append("Using the results from your previous question.")
    else:
        note = f", limited to the first {rows:,}" if dataset.get("truncated") else ""
        lines.append(f"Here are the results: **{rows:,} row{'s' if rows != 1 else ''}**{note}.")
    if include_table:
        lines += ["", markdown_table(dataset["columns"], dataset["rows"], preview_rows)]
    if state.get("analysis_result"):
        lines += ["", "### Business insights", state["analysis_result"]]
    if state.get("chart_spec"):
        where = "published to Datawrapper" if state.get("chart_url") else "shown below"
        lines += ["", f"📊 A {state.get('chart_type') or 'new'} chart is {where}."]
    return "\n".join(lines)


def _llm_answer(state: AgentState, dataset: dict, include_table: bool, settings) -> str:
    sections = [
        f"USER REQUEST: {state.get('user_request', '')}",
        f"EXECUTED SQL: {dataset.get('query', '')}",
        f"RESULT:\n{dataset_preview(dataset, settings.preview_rows)}",
        f"BUSINESS ANALYSIS: {state.get('analysis_result') or 'Not requested.'}",
        f"CHART CREATED: {'yes (' + state.get('chart_type', '') + ')' if state.get('chart_spec') else 'no'}",
        "TABLE: " + ("include a Markdown table of the rows." if include_table
                     else "do not include a table; the app displays the data separately."),
    ]
    if state.get("user_context"):
        sections.insert(0, f"USER NOTES:\n{state['user_context']}")
    return ollama_models.invoke("finalizer", [
        SystemMessage(content=FINALIZER_SYSTEM_PROMPT), HumanMessage(content="\n\n".join(sections))])


def finalize_response(state: AgentState, config: RunnableConfig) -> dict:
    settings = get_settings()
    include_table = configurable(config).get("include_table", True)
    plan = state.get("plan") or []
    datasets = current_datasets(state)
    dataset = datasets[-1] if datasets else None
    errors = list(state.get("errors", []))

    if state.get("schema_question"):
        bind_database(state, config)
        try:
            answer = _schema_answer()
        except Exception as exc:  # noqa: BLE001
            answer = f"I couldn't read the database structure: {exc}"
    elif not plan:
        answer = _chat_answer(state, settings)
    elif "sql" in plan and not state.get("sql_success"):
        answer = _failure_answer(state)
    elif dataset is None:
        answer = ("The query ran successfully but returned **no matching records**."
                  if "sql" in plan else "There is no earlier result to work with. Ask a data question first.")
    else:
        try:
            if settings.finalizer_mode == "llm":
                answer = _llm_answer(state, dataset, include_table, settings)
            else:
                answer = _template_answer(state, dataset, include_table, settings.preview_rows)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Final answer model failed, using template: %s", exc)
            errors.append(f"Final answer model failed: {exc}")
            answer = _template_answer(state, dataset, include_table, settings.preview_rows)

    # What goes into the conversation memory also carries a small data preview,
    # so later follow-ups can refer to the numbers even when the UI shows no table.
    memory_text = answer
    if dataset is not None and not include_table:
        memory_text += "\n\n[Result preview]\n" + dataset_preview(dataset, 8)

    messages = list(state.get("messages", []))
    overflow = len(messages) + 1 - settings.max_stored_messages
    removals = [RemoveMessage(id=m.id) for m in messages[:max(0, overflow)] if getattr(m, "id", None)]

    out = {"final_answer": answer, "messages": [*removals, AIMessage(content=memory_text)]}
    if errors != list(state.get("errors", [])):
        out["errors"] = errors
    return out
