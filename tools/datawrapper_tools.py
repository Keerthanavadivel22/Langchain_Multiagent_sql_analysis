import os
import requests
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

API_BASE = "https://api.datawrapper.de/v3"
TYPE_MAP = {
    "bar": "d3-bars",
    "line": "d3-lines",
    "pie": "d3-pies",
    "scatter": "d3-scatter-plot",
}


def publish_datawrapper_chart(
    df: pd.DataFrame,
    title: str,
    chart_type: str = "bar",
) -> dict:
    """
    Create, upload CSV data and publish a Datawrapper chart.
    Do not call this with sensitive/private business data.
    """
    token = os.getenv("DATAWRAPPER_API_TOKEN")
    if not token:
        raise RuntimeError("DATAWRAPPER_API_TOKEN is missing from .env")
    if df is None or df.empty:
        raise ValueError("Cannot publish an empty DataFrame")

    normalized_type = chart_type.strip().lower()
    if normalized_type not in TYPE_MAP:
        normalized_type = "bar"

    headers = {"Authorization": f"Bearer {token}"}
    session = requests.Session()
    session.headers.update(headers)

    create_response = session.post(
        f"{API_BASE}/charts",
        json={"title": title, "type": TYPE_MAP[normalized_type]},
        timeout=30,
    )
    create_response.raise_for_status()
    chart = create_response.json()
    chart_id = chart.get("id") or chart.get("publicId")
    if not chart_id:
        raise RuntimeError(f"Datawrapper did not return a chart ID: {chart}")

    csv_data = df.to_csv(index=False)
    upload_response = session.put(
        f"{API_BASE}/charts/{chart_id}/data",
        data=csv_data.encode("utf-8"),
        headers={"Content-Type": "text/csv"},
        timeout=60,
    )
    upload_response.raise_for_status()

    publish_response = session.post(
        f"{API_BASE}/charts/{chart_id}/publish",
        json={"callWebhooks": False},
        timeout=60,
    )
    publish_response.raise_for_status()
    published = publish_response.json() if publish_response.content else {}

    public_url = published.get("publicUrl") or f"https://www.datawrapper.de/_/{chart_id}"
    return {"chart_id": chart_id, "public_url": public_url}
