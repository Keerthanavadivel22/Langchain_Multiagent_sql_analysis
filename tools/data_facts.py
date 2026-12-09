"""Helpers that turn result sets into compact, token-efficient text.

Small local models are bad at arithmetic and choke on thousands of rows, so
code computes the facts (totals, min/max, period-over-period change) and the
model only interprets them.
"""
from __future__ import annotations

import re

import pandas as pd

_TIME_NAME_RE = re.compile(r"date|month|year|week|quarter|period|day|time", re.I)
_TIME_VALUE_RE = re.compile(r"^\d{4}([-/]\d{1,2}){0,2}")


def to_dataframe(dataset: dict) -> pd.DataFrame:
    return pd.DataFrame(dataset.get("rows", []), columns=dataset.get("columns", []))


def fmt_number(value) -> str:
    if isinstance(value, bool) or value is None:
        return str(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number == int(number) and abs(number) < 1e15:
        return f"{int(number):,}"
    return f"{number:,.2f}"


def markdown_table(columns: list[str], rows: list[list], max_rows: int = 20) -> str:
    """Markdown table without needing the optional ``tabulate`` package."""
    def cell(value) -> str:
        text = fmt_number(value) if isinstance(value, (int, float)) and not isinstance(value, bool) \
            else ("" if value is None else str(value))
        return text.replace("|", "\\|").replace("\n", " ")

    header = "| " + " | ".join(str(c).replace("|", "\\|") for c in columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    body = ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows[:max_rows]]
    text = "\n".join([header, divider, *body])
    if len(rows) > max_rows:
        text += f"\n\n_Showing the first {max_rows} of {len(rows)} rows._"
    return text


def dataset_preview(dataset: dict, max_rows: int = 20) -> str:
    """CSV preview used for tool feedback to the SQL agent."""
    df = to_dataframe(dataset)
    text = f"row_count={len(df)}\n" + df.head(max_rows).to_csv(index=False)
    if len(df) > max_rows:
        text += f"(showing first {max_rows} of {len(df)} rows)"
    return text


def _is_time_like(series: pd.Series) -> bool:
    if _TIME_NAME_RE.search(str(series.name)):
        return True
    first = series.dropna().astype(str).head(1)
    return bool(len(first)) and bool(_TIME_VALUE_RE.match(first.iloc[0]))


def dataset_facts(dataset: dict, max_rows: int = 40) -> str:
    """Statistics computed by code + a CSV sample, for the analyst prompt."""
    df = to_dataframe(dataset)
    if df.empty:
        return "No rows."
    numeric = list(df.select_dtypes(include="number").columns)
    labels = [c for c in df.columns if c not in numeric]
    label = labels[0] if labels else None

    lines = [f"Rows: {len(df)}. Columns: {', '.join(map(str, df.columns))}."]
    for col in numeric[:4]:
        series = df[col].dropna()
        if series.empty:
            continue
        text = (f"- {col}: total={fmt_number(series.sum())}, mean={fmt_number(series.mean())}, "
                f"min={fmt_number(series.min())}, max={fmt_number(series.max())}")
        if label is not None:
            text += (f" (max at '{df.loc[series.idxmax(), label]}', "
                     f"min at '{df.loc[series.idxmin(), label]}')")
        lines.append(text)

    if label is not None and numeric and len(df) >= 3 and _is_time_like(df[label]):
        metric = numeric[0]
        changes = []
        for i in range(1, len(df)):
            prev, cur = df[metric].iloc[i - 1], df[metric].iloc[i]
            if pd.isna(prev) or pd.isna(cur) or prev == 0:
                pct = "n/a"
            else:
                pct = f"{(cur - prev) / abs(prev) * 100:+.1f}%"
            changes.append(f"{df[label].iloc[i]}: {pct}")
        lines.append(f"- {metric} change vs previous row (rows are in the given order): "
                     + "; ".join(changes[:36]))

    lines.append("DATA (CSV):\n" + df.head(max_rows).to_csv(index=False).strip())
    if len(df) > max_rows:
        lines.append(f"(first {max_rows} of {len(df)} rows shown; statistics above cover all rows)")
    return "\n".join(lines)
