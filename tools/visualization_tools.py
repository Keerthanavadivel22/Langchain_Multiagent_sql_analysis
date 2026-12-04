import os
import re
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from langchain_core.tools import tool

from tools.sql_tools import query_to_dataframe

CHART_DIR = os.path.join("outputs", "charts")
ALLOWED_CHARTS = {"bar", "line", "scatter", "hist"}


@tool
def create_chart(
    query: str,
    chart_type: str,
    x_column: str = "",
    y_column: str = "",
    title: str = "Data analysis chart",
) -> str:
    """Run a read-only SQL query and save a bar, line, scatter or histogram chart.

    For bar/line/scatter, provide x_column and y_column matching query result columns.
    For hist, provide y_column (or leave it empty to use the first numeric column).
    """
    try:
        chart_type = chart_type.lower().strip()
        if chart_type not in ALLOWED_CHARTS:
            return f"Unsupported chart type. Choose one of: {sorted(ALLOWED_CHARTS)}"

        df = query_to_dataframe(query)
        if df.empty:
            return "Cannot create a chart because the query returned no rows."

        os.makedirs(CHART_DIR, exist_ok=True)
        safe_title = re.sub(r"[^A-Za-z0-9_-]+", "_", title).strip("_")[:45] or "chart"
        filename = f"{safe_title}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.png"
        path = os.path.join(CHART_DIR, filename)

        fig, ax = plt.subplots(figsize=(10, 6))

        if chart_type == "hist":
            selected = y_column or (
                df.select_dtypes(include="number").columns[0]
                if not df.select_dtypes(include="number").empty else ""
            )
            if selected not in df.columns:
                plt.close(fig)
                return f"Numeric column not found. Available columns: {list(df.columns)}"
            ax.hist(pd.to_numeric(df[selected], errors="coerce").dropna(), bins=20)
            ax.set_xlabel(selected)
            ax.set_ylabel("Frequency")

        else:
            if x_column not in df.columns or y_column not in df.columns:
                plt.close(fig)
                return f"Please choose valid x_column and y_column. Available columns: {list(df.columns)}"

            if chart_type == "bar":
                ax.bar(df[x_column].astype(str), pd.to_numeric(df[y_column], errors="coerce"))
                ax.tick_params(axis="x", rotation=45)
            elif chart_type == "line":
                ax.plot(df[x_column].astype(str), pd.to_numeric(df[y_column], errors="coerce"), marker="o")
                ax.tick_params(axis="x", rotation=45)
            elif chart_type == "scatter":
                ax.scatter(pd.to_numeric(df[x_column], errors="coerce"),
                           pd.to_numeric(df[y_column], errors="coerce"))
            ax.set_xlabel(x_column)
            ax.set_ylabel(y_column)

        ax.set_title(title)
        fig.tight_layout()
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return f"Chart created successfully: {path}. Query returned {len(df)} rows."
    except Exception as exc:
        return f"Chart creation error: {type(exc).__name__}: {exc}"
