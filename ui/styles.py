import streamlit as st

_CSS = """
<style>
/* Sidebar chat list: full-width, left-aligned, single-line buttons */
section[data-testid="stSidebar"] .stButton > button {
    width: 100%;
    justify-content: flex-start;
    text-align: left;
}
section[data-testid="stSidebar"] .stButton > button p {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
footer { visibility: hidden; }
.block-container { padding-top: 2rem; max-width: 1100px; }
</style>
"""


def inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
