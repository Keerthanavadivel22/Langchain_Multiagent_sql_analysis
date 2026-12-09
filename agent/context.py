"""Small helpers shared by the agent nodes."""
from __future__ import annotations

from typing import Any


def message_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, list):
        content = " ".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content)


def last_human_text(messages: list) -> str:
    for message in reversed(messages or []):
        if getattr(message, "type", "") == "human":
            return message_text(message)
    return ""


def recent_dialogue(messages: list, turns: int, max_chars: int = 500) -> str:
    """Last ``turns`` user/assistant exchanges (excluding the current question),
    each truncated, as plain text for prompts."""
    if turns <= 0 or not messages:
        return ""
    history = list(messages)
    if getattr(history[-1], "type", "") == "human":
        history = history[:-1]          # the current question is passed separately
    lines = []
    for message in history[-turns * 2:]:
        kind = getattr(message, "type", "")
        if kind not in ("human", "ai"):
            continue
        text = " ".join(message_text(message).split())
        if len(text) > max_chars:
            text = text[:max_chars] + "…"
        lines.append(f"{'User' if kind == 'human' else 'Assistant'}: {text}")
    return "\n".join(lines)


def configurable(config: Any) -> dict:
    """The ``configurable`` dict of a LangGraph RunnableConfig (or {})."""
    if isinstance(config, dict):
        return config.get("configurable") or {}
    return {}


def latest_dataset(state: dict) -> dict | None:
    """Most recent stored dataset that actually has rows (may be from an earlier turn)."""
    for dataset in reversed(state.get("sql_datasets") or []):
        if dataset.get("rows"):
            return dataset
    return None


def current_datasets(state: dict) -> list[dict]:
    """Datasets the current turn may use: fresh ones when SQL ran this turn
    (none if it failed), otherwise the previous result of a follow-up."""
    if "sql" in (state.get("plan") or []) and not state.get("sql_success"):
        return []
    return [d for d in state.get("sql_datasets") or [] if d.get("rows")]
