"""Visualization: choose a chart, then publish it to Datawrapper.

Planning is rule-based by default (chart type, x and y columns, title), which
removes a model call and a source of invalid JSON.  VIZ_PLANNER=llm uses the
model instead.  The chart *spec* (with its data) is always returned so the
Streamlit app can draw a local chart when Datawrapper is off or unavailable.
"""
from __future__ import annotations

import json
import logging
import re

import pandas as pd
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from agent.context import configurable, current_datasets
from agent.state import AgentState
from config import get_settings
from models import ollama_models
from prompts.visualization_prompt import VISUALIZATION_SYSTEM_PROMPT
from tools.data_facts import to_dataframe
from tools.datawrapper_tools import datawrapper_available, publish_datawrapper_chart

logger = logging.getLogger(__name__)

ALLOWED_CHART_TYPES = {"bar", "line", "pie", "scatter"}
_TIME_NAME_RE = re.compile(r"date|month|year|week|quarter|period|day|time", re.I)
_TIME_VALUE_RE = re.compile(r"^\d{4}([-/]\d{1,2}){0,2}")
_PIE_HINT_RE = re.compile(r"\b(share|proportion|percentage|breakdown|distribution|split)\b", re.I)
_EXPLICIT_PATTERNS = {
    "pie": r"\bpie\s+(?:chart|graph)\b|\bas\s+an?\s+pie\b",
    "bar": r"\b(?:bar|column)\s+(?:chart|graph)\b|\bas\s+an?\s+bar\b|\bhistogram\b",
    "line": r"\bline\s+(?:chart|graph)\b|\bas\s+an?\s+line\b",
    "scatter": r"\bscatter\s*(?:plot|chart|graph)?\b",
}
MAX_BAR_ROWS, MAX_PIE_SLICES = 30, 9


def requested_chart_type(question: str) -> str | None:
    """A chart type only when the user explicitly names one ("line chart", "as a pie")."""
    q = question.lower()
    for chart_type, pattern in _EXPLICIT_PATTERNS.items():
        if re.search(pattern, q):
            return chart_type
    return None


def _pretty(name: str) -> str:
    return str(name).replace("_", " ").strip().title()


def _columns(df: pd.DataFrame) -> tuple[list[str], list[str]]:
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    return numeric, [c for c in df.columns if c not in numeric]


def _looks_like_time(series: pd.Series) -> bool:
    if _TIME_NAME_RE.search(str(series.name)):
        return True
    first = series.dropna().astype(str).head(1)
    return bool(len(first)) and bool(_TIME_VALUE_RE.match(first.iloc[0]))


def rule_plan(question: str, df: pd.DataFrame) -> dict:
    numeric, others = _columns(df)
    explicit = requested_chart_type(question)

    if len(numeric) >= 2 and not others:
        x, y, auto = numeric[0], numeric[1], "scatter"
    else:
        x = others[0] if others else df.columns[0]
        y = next((c for c in numeric if c != x), numeric[0] if numeric else df.columns[-1])
        if _looks_like_time(df[x]):
            auto = "line"
        elif _PIE_HINT_RE.search(question) and len(df) <= 8:
            auto = "pie"
        else:
            auto = "bar"
    chart_type = explicit or auto
    if chart_type == "scatter" and len(numeric) >= 2 and x not in numeric:
        x, y = numeric[0], numeric[1]
    return {"type": chart_type, "x": x, "y": y, "title": f"{_pretty(y)} by {_pretty(x)}"}


def llm_plan(question: str, df: pd.DataFrame) -> dict:
    text = ollama_models.invoke("visualization", [
        SystemMessage(content=VISUALIZATION_SYSTEM_PROMPT),
        HumanMessage(content=json.dumps({
            "question": question, "columns": list(map(str, df.columns)),
            "sample_rows": df.head(15).astype(object).where(df.head(15).notna(), None).values.tolist(),
        }, default=str)),
    ])
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("Visualization model did not return JSON")
    raw = json.loads(match.group(0))
    base = rule_plan(question, df)               # supplies validated defaults
    chart_type = str(raw.get("chart_type", "")).lower()
    x, y = raw.get("x_column"), raw.get("y_column")
    return {
        "type": requested_chart_type(question) or (chart_type if chart_type in ALLOWED_CHART_TYPES else base["type"]),
        "x": x if x in df.columns else base["x"],
        "y": y if y in df.columns else base["y"],
        "title": str(raw.get("title") or base["title"])[:120],
    }


def prepare_chart_data(df: pd.DataFrame, plan: dict) -> pd.DataFrame:
    """Two columns (x, y), clean and size-limited for readability."""
    data = df[[plan["x"], plan["y"]]].copy() if plan["x"] != plan["y"] else df[[plan["x"]]].copy()
    if plan["type"] != "scatter":
        data[plan["y"]] = pd.to_numeric(data[plan["y"]], errors="coerce")
        data = data.dropna(subset=[plan["y"]])
    if plan["type"] == "bar":
        data = data.head(MAX_BAR_ROWS)
    elif plan["type"] == "pie" and len(data) > MAX_PIE_SLICES + 1:
        ordered = data.sort_values(plan["y"], ascending=False)
        rest = ordered.iloc[MAX_PIE_SLICES:][plan["y"]].sum()
        data = pd.concat([ordered.head(MAX_PIE_SLICES),
                          pd.DataFrame({plan["x"]: ["Other"], plan["y"]: [rest]})], ignore_index=True)
    return data


def visualization_agent_node(state: AgentState, config: RunnableConfig) -> dict:
    settings = get_settings()
    step = state.get("step_index", 0) + 1
    errors = list(state.get("errors", []))
    datasets = current_datasets(state)
    if not datasets:
        return {"step_index": step, "errors": errors + ["No data available for a chart."]}

    df = to_dataframe(datasets[-1])
    question = state.get("user_request", "")
    try:
        plan = llm_plan(question, df) if settings.viz_planner == "llm" else rule_plan(question, df)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Chart planning with the model failed (%s); using rules.", exc)
        plan = rule_plan(question, df)

    data = prepare_chart_data(df, plan)
    if data.empty:
        return {"step_index": step,
                "errors": errors + ["A chart needs a numeric column, but the result has none."]}
    spec = {**plan, "columns": list(map(str, data.columns)), "rows": data.values.tolist(), "note": ""}
    out: dict = {"chart_spec": spec, "chart_type": plan["type"], "step_index": step}

    if not configurable(config).get("publish_charts", True):
        spec["note"] = "Datawrapper publishing is switched off, showing a local chart."
    elif not datawrapper_available():
        spec["note"] = "DATAWRAPPER_API_TOKEN is not set, showing a local chart."
    else:
        try:
            result = publish_datawrapper_chart(data, plan["title"], plan["type"])
            out.update(chart_url=result["public_url"], chart_id=result["chart_id"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Datawrapper failed: %s", exc)
            spec["note"] = f"Datawrapper failed, showing a local chart. ({exc})"
            out["errors"] = errors + [f"Chart: {exc}"]
    return out
