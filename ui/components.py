"""Rendering of chat messages and their artifacts (chart, results, SQL)."""
from __future__ import annotations

import html
import re

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from tools.data_facts import to_dataframe

_DW_EMBED = (
    '<iframe title="{title}" aria-label="Chart" src="https://datawrapper.dwcdn.net/{cid}/" '
    'scrolling="no" frameborder="0" style="width:0;min-width:100%!important;border:none;" '
    'height="{height}" data-external="1"></iframe>'
    '<script>!function(){"use strict";window.addEventListener("message",(function(a){'
    'if(void 0!==a.data["datawrapper-height"]){var e=document.querySelectorAll("iframe");'
    'for(var t in a.data["datawrapper-height"])for(var r=0;r<e.length;r++)'
    'if(e[r].contentWindow===a.source){var i=a.data["datawrapper-height"][t]+"px";'
    'e[r].style.height=i}}}))}();</script>'
)


def escape_markdown(text: str) -> str:
    """Stop Streamlit from turning '$1,000 ... $2,000' into LaTeX."""
    return (text or "").replace("$", "\\$")


def datawrapper_embed_html(chart_id: str, title: str = "Chart", height: int = 440) -> str:
    if not re.fullmatch(r"[A-Za-z0-9]+", chart_id or ""):
        raise ValueError("Invalid chart id")
    return (_DW_EMBED.replace("{title}", html.escape(title or "Chart", quote=True))
            .replace("{cid}", chart_id).replace("{height}", str(height)))


def _embed_datawrapper(chart_id: str, title: str, height: int = 470) -> None:
    """Embed a published chart. Newer Streamlit: st.iframe (components.html is deprecated)."""
    if not re.fullmatch(r"[A-Za-z0-9]+", chart_id or ""):
        raise ValueError("Invalid chart id")
    url = f"https://datawrapper.dwcdn.net/{chart_id}/"
    if hasattr(st, "iframe"):
        st.iframe(url, height=height, alt=title or "Chart")
    else:                                    # older Streamlit versions
        components.html(datawrapper_embed_html(chart_id, title), height=height, scrolling=False)


def render_chart(chart: dict, key: str) -> None:
    """Datawrapper iframe when published, otherwise a local Streamlit chart."""
    if chart.get("title"):
        st.markdown(f"**{escape_markdown(chart['title'])}**")
    if chart.get("id"):
        _embed_datawrapper(chart["id"], chart.get("title", "Chart"))
        if chart.get("url"):
            st.markdown(f"[Open in Datawrapper ↗]({chart['url']})")
        return

    if chart.get("note"):
        st.info(chart["note"])
    df = pd.DataFrame(chart.get("rows", []), columns=chart.get("columns", []))
    x, y = chart.get("x"), chart.get("y")
    if df.empty or x not in df.columns or y not in df.columns or x == y:
        st.dataframe(df, hide_index=True)
    elif chart.get("type") == "line":
        st.line_chart(df, x=x, y=y)
    elif chart.get("type") == "scatter":
        st.scatter_chart(df, x=x, y=y)
    else:
        st.bar_chart(df, x=x, y=y)


def render_dataset(dataset: dict, key: str) -> None:
    df = to_dataframe(dataset)
    count = dataset.get("row_count", len(df))
    suffix = " - showing the first rows only (row limit reached)" if dataset.get("truncated") else ""
    st.caption(f"{count:,} row{'s' if count != 1 else ''}{suffix}")
    st.dataframe(df, hide_index=True)
    st.download_button("⬇️ Download CSV", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name="query_results.csv", mime="text/csv", key=f"dl_{key}")


def render_artifacts(artifacts: dict, key: str) -> None:
    if not artifacts:
        return
    chart = artifacts.get("chart")
    datasets = artifacts.get("datasets") or []
    sql = artifacts.get("sql_query")

    labels = (["📊 Chart"] if chart else []) + (["📋 Results"] if datasets else []) \
        + (["🧾 SQL"] if sql else [])
    if labels:
        for label, tab in zip(labels, st.tabs(labels)):
            with tab:
                if label.endswith("Chart"):
                    render_chart(chart, key)
                elif label.endswith("Results"):
                    for number, dataset in enumerate(datasets):
                        if len(datasets) > 1:
                            st.markdown(f"**Query {number + 1}**")
                        render_dataset(dataset, f"{key}_{number}")
                else:
                    st.code(sql, language="sql")

    for warning in artifacts.get("warnings", []):
        st.caption(f"⚠️ {warning}")
    if artifacts.get("elapsed_s") is not None:
        db_note = f" · 🗄️ {artifacts['database']}" if artifacts.get("database") else ""
        st.caption(f"⏱ {artifacts['elapsed_s']}s{db_note}")


def render_message(message: dict) -> None:
    with st.chat_message(message["role"]):
        st.markdown(escape_markdown(message["content"]))
        if message["role"] == "assistant":
            render_artifacts(message.get("artifacts") or {}, str(message["id"]))
