"""Streamlit entry point:  streamlit run app.py"""
import streamlit as st

from config import setup_logging

setup_logging()
st.set_page_config(page_title="SQL Data Analyst", page_icon="📊", layout="wide",
                   initial_sidebar_state="expanded")


@st.cache_resource(show_spinner=False)
def _init_storage() -> bool:
    """Create the application tables once per server process."""
    from persistence import db
    db.ensure_schema()
    return True


def main() -> None:
    try:
        from ui.auth import require_login
        from ui.chat import init_state, load_messages, render_chat
        from ui.sidebar import render_sidebar
        from ui.styles import inject_css
    except ImportError as exc:
        st.error(f"A required package is missing: {exc}. Run `pip install -r requirements.txt`.")
        st.stop()

    inject_css()
    try:
        _init_storage()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Cannot prepare the application database: {exc}")
        st.info("Check DB_HOST / DB_USER / DB_PASSWORD / DB_NAME (or APP_DB_*) in your .env file "
                "and that the account may CREATE tables in that database.")
        st.stop()

    init_state()
    user = require_login()
    load_messages(user)
    render_sidebar(user)
    render_chat(user)


main()
