"""Autonomous SQL agent: generate -> execute -> repair loop.

Changes vs the original:
  * the schema is placed in the prompt (no wasted "inspect_database" model call)
  * stops right after the first successful query (SQL_EARLY_STOP) instead of
    asking the model for a "final answer" nobody used
  * tool feedback is a small CSV preview, not up to 2000 rows of JSON
  * the model sees its own previous actions (AIMessage) and gets one chance to
    repair a malformed reply
  * follow-ups: recent dialogue, previous SQL and user notes are supplied
"""
from __future__ import annotations

import logging
import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from agent.action_parser import parse_agent_action
from agent.context import recent_dialogue
from agent.state import AgentState
from config import get_settings
from database.context import bind_database
from database.schema import get_schema_text
from models import ollama_models
from prompts.sql_prompt import SQL_AGENT_PROMPT
from tools.data_facts import dataset_preview
from tools.task_tools import execute_agent_tool, get_available_tools

logger = logging.getLogger(__name__)
MAX_PARSE_FAILURES = 2


def normalize_query(query: str) -> str:
    return re.sub(r"\s+", " ", query.strip()).rstrip(";").lower()


def _build_question(state: AgentState, settings) -> str:
    parts = []
    dialogue = recent_dialogue(state.get("messages", []), settings.history_turns)
    if dialogue:
        parts.append(f"CONVERSATION (for follow-up questions):\n{dialogue}")
        if state.get("sql_query"):
            parts.append(f"PREVIOUS SQL:\n{state['sql_query']}")
    if state.get("user_context"):
        parts.append(f"USER NOTES:\n{state['user_context']}")
    parts.append(f"USER QUESTION:\n{state['user_request']}")
    return "\n\n".join(parts)


def _matching_tables(question: str) -> list[str]:
    """Tables whose name appears (singular or plural) in the question."""
    try:
        from database.schema import get_database_schema

        tables = list(get_database_schema())
    except Exception:  # noqa: BLE001
        return []
    words = {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", (question or "").lower())}
    found = []
    for table in tables:
        parts = {p.rstrip("s") for p in table.lower().split("_") if len(p) >= 4}
        if parts & words:
            found.append(table)
    return found


def sql_agent_node(state: AgentState, config: RunnableConfig) -> dict:
    bind_database(state, config)
    settings = get_settings()
    step = state.get("step_index", 0) + 1

    successes: list[dict] = []
    failed: dict[str, int] = {}
    succeeded: set[str] = set()
    last_error = ""

    def finish(error: str = "") -> dict:
        out = {
            "sql_success": bool(successes),
            "sql_error": "" if successes else (error or last_error or "No data was retrieved."),
            "step_index": step,
        }
        if successes:                 # on failure keep the previous result for follow-ups
            out["sql_datasets"] = successes
            out["sql_query"] = successes[-1]["query"]
        return out

    try:
        system_prompt = (SQL_AGENT_PROMPT
                         .replace("{schema}", get_schema_text())
                         .replace("{tools}", get_available_tools()))
        messages: list = [SystemMessage(content=system_prompt),
                          HumanMessage(content=_build_question(state, settings))]
        parse_failures = 0
        refused_once = False

        for iteration in range(1, settings.sql_max_iterations + 1):
            reply = ollama_models.invoke("sql", messages)
            logger.info("SQL agent iteration %d: %s", iteration, reply[:300])

            try:
                action = parse_agent_action(reply)
            except ValueError as exc:
                parse_failures += 1
                if successes:
                    break                       # we already have data; good enough
                if parse_failures > MAX_PARSE_FAILURES:
                    raise
                messages += [AIMessage(content=reply), HumanMessage(content=(
                    f"Your reply was invalid ({exc}). Return exactly one JSON object like "
                    '{"action": "execute_sql", "arguments": {"query": "SELECT ..."}}.'))]
                continue

            name, args = action["action"], action["arguments"]

            if name == "final_answer":
                if successes:
                    break
                if failed:
                    raise RuntimeError("The model tried to finish after only failed SQL queries.")
                text = str((args or {}).get("answer", "")).strip()
                if text.upper().startswith("NOT_AVAILABLE"):
                    matches = _matching_tables(state.get("user_request", ""))
                    if matches and not refused_once:
                        refused_once = True      # small models give up too easily: push back once
                        messages += [AIMessage(content=reply), HumanMessage(content=(
                            f"The schema DOES contain matching table(s): {', '.join(matches)}. "
                            "Write and execute the SQL query now."))]
                        continue
                    note = text.split(":", 1)[1].strip() if ":" in text else ""
                    return finish(note or "The selected database has no table that can answer this question.")
                messages += [AIMessage(content=reply), HumanMessage(content=(
                    "You have not run any query yet. Write and execute the SQL query now."))]
                continue

            if name == "inspect_database":
                feedback = execute_agent_tool(name, args)
                tool_text = feedback.get("schema") or feedback.get("error", "")

            else:  # execute_sql
                key = normalize_query(args["query"])
                if key in failed:
                    failed[key] += 1
                    if failed[key] >= 2:
                        raise RuntimeError("The model kept repeating the same failing SQL query.")
                    tool_text = ("ERROR: this exact query already failed. Fix it using the "
                                 "previous error; do not repeat it.")
                elif key in succeeded:
                    break
                else:
                    result = execute_agent_tool(name, args)
                    if result.get("success"):
                        succeeded.add(key)
                        dataset = {k: result[k] for k in
                                   ("query", "columns", "rows", "row_count", "truncated")}
                        successes.append(dataset)
                        logger.info("SQL ok: %d rows", dataset["row_count"])
                        if settings.sql_early_stop:
                            break
                        tool_text = dataset_preview(dataset, settings.preview_rows)
                    else:
                        failed[key] = 1
                        last_error = str(result.get("error", "Unknown SQL error"))
                        logger.info("SQL failed: %s", last_error)
                        tool_text = f"SQL ERROR: {last_error}"

            messages += [AIMessage(content=reply), HumanMessage(content=(
                f"TOOL RESULT:\n{tool_text}\n\n"
                "If it failed, fix the query using the error (never repeat a failed query). "
                "If the data answers the question, reply with final_answer. JSON only."))]
        else:
            if not successes:
                raise RuntimeError(f"SQL agent reached its limit of {settings.sql_max_iterations} steps.")

        if not successes:
            raise RuntimeError("The SQL agent finished without retrieving any data.")
        return finish()

    except Exception as exc:  # noqa: BLE001 - reported to the user, never crashes the graph
        message = f"SQL agent failed: {type(exc).__name__}: {exc}"
        logger.warning(message)
        if isinstance(exc, ollama_models.LLMError):
            return finish(error=str(exc))
        if last_error:
            message += f" Last database error: {last_error}"
        return finish(error=message)
