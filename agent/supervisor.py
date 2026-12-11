"""Supervisor: loads memory, resets per-turn fields and plans the steps."""
from __future__ import annotations

import json
import logging
import re

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from agent import intent
from agent.context import configurable, last_human_text, latest_dataset
from agent.state import AgentState
from config import get_settings
from database.context import default_database, resolve_database
from models import ollama_models
from persistence import long_term_memory
from prompts.supervisor_prompt import SUPERVISOR_SYSTEM_PROMPT

logger = logging.getLogger(__name__)

def _turn_reset() -> dict:
    """Per-turn fields are cleared at the start of every turn so nothing from the
    previous question leaks into this one (state persists per thread)."""
    return {
        "analysis_result": "", "chart_spec": {}, "chart_type": "", "chart_url": "",
        "chart_id": "", "final_answer": "", "sql_error": "", "sql_success": False,
        "saved_memories": [], "reused_data": False, "schema_question": False,
    }


def _llm_flags(question: str) -> dict:
    """Optional model-based classification (SUPERVISOR_MODE=llm)."""
    text = ollama_models.invoke("supervisor", [
        SystemMessage(content=SUPERVISOR_SYSTEM_PROMPT),
        HumanMessage(content="Classify this user request. Return only the required JSON "
                             f"fields.\n\nUSER REQUEST: {question}"),
    ])
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("Supervisor did not return JSON")
    return json.loads(match.group(0))


def supervisor_plan(state: AgentState, config: RunnableConfig) -> dict:
    settings = get_settings()
    question = (state.get("user_request") or last_human_text(state.get("messages", []))).strip()
    user_id = configurable(config).get("user_id")
    errors: list[str] = []

    # ---- long-term memory: save new facts, then load notes for this user
    saved: list[str] = []
    notes = ""
    if user_id is not None:
        try:
            fact = intent.extract_memory(question)
            if fact:
                long_term_memory.put(int(user_id), fact)
                saved.append(fact)
            notes = long_term_memory.render_for_prompt(int(user_id), question)
        except Exception as exc:  # noqa: BLE001 - memory must never break a chat turn
            logger.warning("Long-term memory unavailable: %s", exc)

    database = resolve_database(configurable(config).get("database"))
    previous_db = state.get("data_database") or default_database()
    # Data fetched from another database must not be reused for a follow-up.
    has_data = latest_dataset(state) is not None and previous_db == database
    flags = intent.classify(question, has_previous_data=has_data)
    needs_chart, needs_analysis = flags["needs_chart"], flags["needs_analysis"]

    if not question:
        plan, errors = [], ["Empty user request."]
    elif flags["chat_only"] or flags["schema"]:
        plan = []
    else:
        if settings.supervisor_mode == "llm" and not flags["reuse_data"]:
            try:
                needs_chart = needs_chart or _llm_flags(question).get("needs_visualization") is True
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM classification failed, using rules: %s", exc)
        if not needs_chart and intent.prefers_charts(notes):
            needs_chart = True            # saved preference: chart with every data question
        plan = [] if flags["reuse_data"] else ["sql"]
        if needs_analysis:
            plan.append("analyst")
        if needs_chart:
            plan.append("visualization")
        if not plan:                      # reuse flagged but nothing to run
            plan = ["sql"]

    logger.info("Plan for %r: %s (reuse=%s, memory=%s)", question[:80], plan,
                flags["reuse_data"], bool(saved))
    return {
        **_turn_reset(),
        "user_request": question,
        "data_database": database,
        "user_context": notes,
        "saved_memories": saved,
        "reused_data": bool(flags["reuse_data"]),
        "schema_question": bool(flags["schema"]) and bool(question),
        "plan": plan,
        "step_index": 0,
        "errors": errors,
    }
