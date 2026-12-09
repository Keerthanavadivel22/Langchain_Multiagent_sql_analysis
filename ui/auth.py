"""Login / sign-up screen (accounts live in MySQL, passwords are PBKDF2-hashed)."""
from __future__ import annotations

import time

import streamlit as st

from config import get_settings
from persistence import users


def _sign_in_form() -> None:
    with st.form("sign_in"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        try:
            user = users.authenticate(username, password)
        except Exception as exc:  # noqa: BLE001
            st.error(f"Database unavailable: {exc}")
            return
        if user:
            st.session_state.user = user
            st.rerun()
        time.sleep(1)  # slow down password guessing
        st.error("Invalid username or password.")


def _sign_up_form() -> None:
    with st.form("sign_up"):
        username = st.text_input("Choose a username")
        password = st.text_input("Choose a password (min 8 characters)", type="password")
        confirm = st.text_input("Repeat password", type="password")
        submitted = st.form_submit_button("Create account", type="primary")
    if submitted:
        if password != confirm:
            st.error("Passwords do not match.")
            return
        try:
            st.session_state.user = users.register(username, password)
        except ValueError as exc:
            st.error(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Database unavailable: {exc}")
            return
        st.rerun()


def require_login() -> dict:
    """Return the signed-in user, or show the login screen and stop the script."""
    settings = get_settings()
    if not settings.auth_enabled:       # single-user mode
        if "user" not in st.session_state:
            st.session_state.user = users.get_or_create_local_user()
        return st.session_state.user

    if st.session_state.get("user"):
        return st.session_state.user

    _, middle, _ = st.columns([1, 1.4, 1])
    with middle:
        st.markdown("## 📊 SQL Data Analyst")
        st.caption("Ask questions about your database in plain English.")
        if settings.allow_signup:
            sign_in, sign_up = st.tabs(["Sign in", "Create account"])
            with sign_in:
                _sign_in_form()
            with sign_up:
                _sign_up_form()
        else:
            _sign_in_form()
    st.stop()
