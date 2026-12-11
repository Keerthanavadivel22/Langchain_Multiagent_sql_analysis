"""Sidebar: chats, settings, long-term memory and system status."""
from __future__ import annotations

import streamlit as st

from config import get_settings
from database.connection import test_connection
from database.context import default_database, list_databases
from models.ollama_models import check_ollama
from persistence import chats, long_term_memory
from services import chat_service


# ---- callbacks (run before the script reruns, so state is ready) ----------

def _new_chat() -> None:
    st.session_state.thread_id = None


def _select_thread(thread_id: str) -> None:
    st.session_state.thread_id = thread_id


def _delete_memory(user_id: int, memory_id: int) -> None:
    long_term_memory.delete(user_id, memory_id)


# ---- sections --------------------------------------------------------------

def _chat_list(user: dict) -> None:
    st.button("➕ New chat", key="new_chat", on_click=_new_chat, type="primary")
    threads = chats.list_threads(user["id"], limit=50)
    active = st.session_state.thread_id
    if not threads:
        st.caption("No chats yet. Ask your first question →")
    for thread in threads:
        is_active = thread["thread_id"] == active
        st.button(("● " if is_active else "") + thread["title"], key=f"thread_{thread['thread_id']}",
                  on_click=_select_thread, args=(thread["thread_id"],),
                  type="primary" if is_active else "secondary")

    current = next((t for t in threads if t["thread_id"] == active), None)
    if not current:
        return
    with st.expander("Manage this chat"):
        title = st.text_input("Title", value=current["title"], key=f"title_{active}")
        if st.button("Rename", key="rename_chat"):
            chats.rename_thread(user["id"], active, title)
            st.rerun()
        st.download_button("⬇️ Download chat (.md)",
                           chats.export_markdown(current["title"], st.session_state.messages),
                           file_name="chat.md", mime="text/markdown", key="export_chat")
        confirm = st.checkbox("Confirm delete", key=f"confirm_{active}")
        if st.button("🗑 Delete chat", key="delete_chat", disabled=not confirm):
            chat_service.delete_chat(user["id"], active)
            st.session_state.thread_id = None
            st.rerun()


@st.cache_data(ttl=60, show_spinner=False)
def _databases() -> tuple[list[str], str]:
    try:
        return list_databases(), ""
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {exc}"


def _database_section() -> None:
    names, error = _databases()
    if error or not names:
        st.caption(f"Database: {default_database() or '(not set)'}"
                   + (f" - could not list databases ({error})" if error else ""))
        return
    if st.session_state.get("database") not in names:
        st.session_state.database = names[0]
    st.selectbox("🗄️ Database", names, key="database",
                 help="The database the assistant queries. Each answer remembers which one "
                      "it used, so re-opening a chat switches back to it.")


def _settings_section() -> None:
    token_set = bool(get_settings().datawrapper_token)
    st.toggle("Publish charts to Datawrapper", key="publish_charts", disabled=not token_set,
              help="Published charts are public to anyone with the link. "
                   "Turn off to draw charts locally instead.")
    if not token_set:
        st.caption("Set DATAWRAPPER_API_TOKEN in .env to enable Datawrapper.")


def _memory_section(user: dict) -> None:
    with st.expander("🧠 Long-term memory"):
        st.caption("Notes the assistant remembers in every chat. "
                   "Say “remember that …” in the chat, or add one here.")
        for item in long_term_memory.list_memories(user["id"]):
            left, right = st.columns([5, 1])
            left.write(item["content"])
            right.button("✕", key=f"del_mem_{item['id']}", on_click=_delete_memory,
                         args=(user["id"], item["id"]))
        with st.form("add_memory", clear_on_submit=True):
            text = st.text_input("New note", placeholder="e.g. Amounts are in INR")
            if st.form_submit_button("Remember") and text.strip():
                long_term_memory.put(user["id"], text)
                st.rerun()


@st.cache_data(ttl=30, show_spinner=False)
def _health() -> dict:
    def mysql(pool: str) -> str:
        try:
            test_connection(pool)
            return ""
        except Exception as exc:  # noqa: BLE001
            return f"{type(exc).__name__}: {exc}"

    return {"ollama": check_ollama(), "data_db": mysql("data"), "app_db": mysql("app")}


def _status_section() -> None:
    with st.expander("System status"):
        health = _health()
        ollama = health["ollama"]
        st.caption(("✅" if ollama["ok"] else "❌") + " Ollama" + (f" - {ollama['error']}" if ollama["error"] else ""))
        st.caption(("✅" if not health["data_db"] else "❌") + " Business database"
                   + (f" - {health['data_db']}" if health["data_db"] else ""))
        st.caption(("✅" if not health["app_db"] else "❌") + " App storage (chats, memory)"
                   + (f" - {health['app_db']}" if health["app_db"] else ""))
        st.caption(("✅" if get_settings().datawrapper_token else "➖") + " Datawrapper token")
        if st.button("Refresh", key="refresh_health"):
            _health.clear()
            _databases.clear()
            st.rerun()


def render_sidebar(user: dict) -> None:
    with st.sidebar:
        st.markdown("### 📊 SQL Data Analyst")
        _chat_list(user)
        st.divider()
        _database_section()
        _settings_section()
        _memory_section(user)
        _status_section()
        st.divider()
        st.caption(f"Signed in as **{user['username']}**")
        if get_settings().auth_enabled and st.button("Sign out", key="sign_out"):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()
