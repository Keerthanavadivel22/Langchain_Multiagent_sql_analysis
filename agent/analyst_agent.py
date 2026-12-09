"""Business analyst: interprets the result set.

Code pre-computes the statistics (totals, min/max, period-over-period change)
and only a bounded sample of rows is sent, so a small local model neither
overflows its context window nor makes arithmetic mistakes.
"""
from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage

from agent.context import current_datasets
from agent.state import AgentState
from config import get_settings
from models import ollama_models
from prompts.analyst_prompt import ANALYST_SYSTEM_PROMPT
from tools.data_facts import dataset_facts

logger = logging.getLogger(__name__)
MAX_ANALYST_ROWS = 40


def analyst_agent_node(state: AgentState) -> dict:
    step = state.get("step_index", 0) + 1
    datasets = current_datasets(state)

    if not datasets:
        return {"analysis_result": "", "step_index": step,
                "errors": list(state.get("errors", [])) + ["Analysis skipped: no result rows were available."]}

    parts = []
    if state.get("user_context"):
        parts.append(f"USER NOTES:\n{state['user_context']}")
    parts.append(f"BUSINESS QUESTION: {state.get('user_request', '')}")
    for number, dataset in enumerate(datasets[-2:], start=1):
        parts.append(f"DATASET {number} (SQL: {' '.join(dataset.get('query', '').split())})\n"
                     + dataset_facts(dataset, MAX_ANALYST_ROWS))

    try:
        analysis = ollama_models.invoke("analyst", [
            SystemMessage(content=ANALYST_SYSTEM_PROMPT),
            HumanMessage(content="\n\n".join(parts)),
        ])
        if analysis.startswith("```"):
            lines = analysis.splitlines()
            analysis = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:]).strip()
        return {"analysis_result": analysis, "step_index": step}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Analyst failed: %s", exc)
        return {"analysis_result": "", "step_index": step,
                "errors": list(state.get("errors", [])) + [f"Business analysis failed: {exc}"]}
