"""Main chat area."""
from __future__ import annotations

import uuid

import streamlit as st

from persistence import chats
from services.chat_service import stream_turn
from ui.components import escape_markdown, render_artifacts, render_message

EXAMPLES = [
    "Show monthly revenue",
    "Top 5 customers by total spending",
    "Analyze monthly revenue and create a line chart",
    "Create a bar chart of the top 5 products",
]


def init_state() -> None:
    defaults = {"thread_id": None, "loaded_thread": "__unset__", "messages": [],
                "publish_charts": True, "pending_prompt": None}
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def load_messages(user: dict) -> None:
    """(Re)load the stored conversation whenever the active chat changes."""
    thread_id = st.session_state.thread_id
    if st.session_state.loaded_thread == thread_id:
        return
    st.session_state.messages = chats.get_messages(user["id"], thread_id) if thread_id else []
    st.session_state.loaded_thread = thread_id
    # Re-opening a chat switches back to the database it last used.
    for message in reversed(st.session_state.messages):
        used = (message.get("artifacts") or {}).get("database")
        if used:
            st.session_state.database = used
            break


def _use_example(text: str) -> None:
    st.session_state.pending_prompt = text


def _run_turn(user: dict, prompt: str) -> None:
    new_chat = st.session_state.thread_id is None
    if new_chat:
        thread = chats.create_thread(user["id"], prompt)
        st.session_state.thread_id = thread["thread_id"]
        st.session_state.loaded_thread = thread["thread_id"]
    thread_id = st.session_state.thread_id

    user_message = {"id": f"u-{uuid.uuid4().hex[:8]}", "role": "user", "content": prompt, "artifacts": {}}
    render_message(user_message)

    result: dict = {}
    with st.chat_message("assistant"):
        with st.status("Working on it…", expanded=True) as status:
            for event in stream_turn(user["id"], thread_id, prompt,
                                     publish_charts=bool(st.session_state.publish_charts),
                                     include_table=False,
                                     database=st.session_state.get("database")):
                if event["type"] == "progress":
                    if event.get("done"):
                        st.write(f"✅ {event['done']}")
                    status.update(label=f"{event['label']}…" if event["label"] != "Done" else "Done")
                else:
                    result = event
            failed = bool(result.get("error"))
            status.update(label="Something went wrong" if failed else "Done",
                          state="error" if failed else "complete", expanded=False)
        st.markdown(escape_markdown(result["answer"]))
        render_artifacts(result["artifacts"], str(result["message_id"]))

    assistant_message = {"id": result["message_id"], "role": "assistant",
                         "content": result["answer"], "artifacts": result["artifacts"]}
    st.session_state.messages += [user_message, assistant_message]
    if new_chat:
        st.rerun()          # refresh the sidebar so the new chat appears


def render_chat(user: dict) -> None:
    st.markdown("## Ask your data")
    messages = st.session_state.messages
    if not messages:
        st.caption("Ask a question in plain English. Add “chart” for a chart, or “analyze” "
                   "for business insights. Follow-ups like “plot that as a pie chart” work too.")
        for example in EXAMPLES:
            st.button(example, key=f"example_{example}", on_click=_use_example, args=(example,))

    for message in messages:
        render_message(message)

    prompt = st.chat_input("Ask a question about your data…")
    if not prompt and st.session_state.pending_prompt:
        prompt, st.session_state.pending_prompt = st.session_state.pending_prompt, None
    if prompt:
        _run_turn(user, prompt.strip())
