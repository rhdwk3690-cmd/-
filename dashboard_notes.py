"""Optional explanatory copy shared by every page, scoped to one viewer."""
import streamlit as st


def show_notes():
    return st.session_state.get("dashboard_show_notes", False)


def note(text, *, short=None):
    """Keep dates, results or status in compact mode without emitting empty blocks."""
    visible = text if show_notes() else short
    if visible:
        st.caption(visible)


def _changed(key):
    st.session_state["dashboard_show_notes"] = st.session_state[key]


def notes_toggle(container, location):
    # Desktop sidebar and mobile menu both render on each run. Sync before
    # creating each widget so switching screen sizes keeps the same setting.
    key = "dashboard_notes_" + location
    st.session_state[key] = show_notes()
    container.toggle("설명 보기", key=key, on_change=_changed, args=(key,))
