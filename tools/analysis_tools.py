from langchain_core.tools import tool

from tools.sql_tools import query_to_dataframe


@tool
def analyze_sql_result(query: str) -> str:
    """
    Execute a query and automatically compute descriptive statistics.

    Use this tool whenever the user asks for:
    - statistics
    - summary statistics
    - averages
    - distributions
    - numeric analysis
    - min/max values
    - quartiles

    Prefer this tool over execute_sql for statistical analysis.
    """
    try:
        df = query_to_dataframe(query)
        if df.empty:
            return "The query returned no rows to analyze."

        numeric = df.select_dtypes(include="number")
        if numeric.empty:
            return (
                f"Rows: {len(df)}\nColumns: {list(df.columns)}\n"
                "No numeric columns were returned for statistical analysis."
            )

        return (
            f"Rows: {len(df)}\n"
            f"Columns: {list(df.columns)}\n"
            f"Numeric summary:\n{numeric.describe().to_string()}"
        )
    except Exception as exc:
        return f"Analysis error: {type(exc).__name__}: {exc}"
