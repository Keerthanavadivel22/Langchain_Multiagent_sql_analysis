"""Datawrapper client: create -> upload CSV -> publish.

NOTE: published Datawrapper charts are reachable by anyone who has the URL.
Do not publish confidential data (the Streamlit sidebar has an on/off switch).
"""
from __future__ import annotations

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import get_settings

API_BASE = "https://api.datawrapper.de/v3"
EMBED_BASE = "https://datawrapper.dwcdn.net"
TYPE_MAP = {
    "bar": "d3-bars",
    "line": "d3-lines",
    "pie": "d3-pies",
    "scatter": "d3-scatter-plot",
}


class DatawrapperError(RuntimeError):
    """Raised with a human-readable message when the Datawrapper API fails."""


def _session(token: str) -> requests.Session:
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=1.0, status_forcelist=(429, 502, 503, 504),
                  allowed_methods=None, raise_on_status=False)
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update({"Authorization": f"Bearer {token}"})
    return session


def _check(response: requests.Response, action: str) -> None:
    if response.ok:
        return
    try:
        detail = response.json().get("message") or response.text
    except ValueError:
        detail = response.text
    hint = ""
    if response.status_code in (401, 403):
        hint = " Check DATAWRAPPER_API_TOKEN and that it has chart:read/write scopes."
    raise DatawrapperError(
        f"Datawrapper could not {action} (HTTP {response.status_code}): "
        f"{str(detail)[:200]}.{hint}"
    )


def datawrapper_available() -> bool:
    return bool(get_settings().datawrapper_token)


def publish_datawrapper_chart(df: pd.DataFrame, title: str, chart_type: str = "bar") -> dict:
    """Create, fill and publish a chart. Returns chart_id, public_url, embed_url."""
    token = get_settings().datawrapper_token
    if not token:
        raise DatawrapperError("DATAWRAPPER_API_TOKEN is not set in .env")
    if df is None or df.empty:
        raise ValueError("Cannot publish an empty DataFrame")

    chart_type = chart_type.strip().lower()
    if chart_type not in TYPE_MAP:
        chart_type = "bar"

    session = _session(token)
    try:
        created = session.post(f"{API_BASE}/charts", timeout=30,
                               json={"title": title, "type": TYPE_MAP[chart_type]})
        _check(created, "create the chart")
        chart = created.json()
        chart_id = chart.get("id") or chart.get("publicId")
        if not chart_id:
            raise DatawrapperError(f"Datawrapper returned no chart id: {chart}")

        uploaded = session.put(f"{API_BASE}/charts/{chart_id}/data", timeout=60,
                               data=df.to_csv(index=False).encode("utf-8"),
                               headers={"Content-Type": "text/csv"})
        _check(uploaded, "upload the chart data")

        published = session.post(f"{API_BASE}/charts/{chart_id}/publish", timeout=60,
                                 json={"callWebhooks": False})
        _check(published, "publish the chart")
        body = published.json() if published.content else {}
    except requests.RequestException as exc:
        raise DatawrapperError(f"Could not reach Datawrapper: {exc}") from exc

    data = body.get("data", body) if isinstance(body, dict) else {}
    embed_url = f"{EMBED_BASE}/{chart_id}/"
    return {
        "chart_id": chart_id,
        "public_url": data.get("publicUrl") or embed_url,
        "embed_url": embed_url,
    }
