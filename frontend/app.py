"""CodeMentor AI — Streamlit SaaS Frontend Entrypoint."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from frontend import api_client
from frontend.styles import CUSTOM_CSS
from frontend.views import (
    auth_view,
    dashboard_view,
    editor_view,
    memory_view,
    progress_view,
    quiz_view,
    settings_view,
    tutor_view,
)

st.set_page_config(
    page_title="CodeMentor AI — Intelligent Programming Tutor",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

NAV_PAGES = [
    "Dashboard",
    "AI Tutor Chat",
    "Code Editor",
    "Practice & Quizzes",
    "Learning Progress",
    "My Memory",
    "Settings",
]


def _render_sidebar_status() -> None:
    try:
        h = api_client.cached_health(ttl_seconds=15.0)
        db_dot = "dot-ok" if h["database"]["connected"] else "dot-err"
        ch_dot = "dot-ok" if h["chromadb"]["connected"] else "dot-err"
        llm_dot = "dot-ok" if h["llm"]["configured"] else "dot-warn"
        exec_dot = "dot-ok" if h["code_execution"]["configured"] else "dot-warn"
        st.markdown(
            f"""
            <div style="margin-top:0.8rem;padding-top:0.8rem;border-top:1px solid #1e293b;">
                <div class="cm-status-row"><span class="{db_dot}">●</span> DB ({h['database']['dialect']})</div>
                <div class="cm-status-row"><span class="{ch_dot}">●</span> ChromaDB ({h['chromadb']['kb_chunks']} chunks)</div>
                <div class="cm-status-row"><span class="{llm_dot}">●</span> LLM ({h['llm']['provider'] or 'unconfigured'})</div>
                <div class="cm-status-row"><span class="{exec_dot}">●</span> Sandbox ({h['code_execution']['provider'] if h['code_execution']['configured'] else 'unconfigured'})</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    except api_client.APIError:
        st.markdown(
            '<div class="cm-status-row" style="margin-top:0.8rem;"><span class="dot-err">●</span> Backend offline</div>',
            unsafe_allow_html=True,
        )


def main() -> None:
    with st.sidebar:
        st.markdown(
            '<div class="cm-brand">Code<span>Mentor</span> AI</div>'
            '<div class="cm-tagline">Tutor with Long-Term Memory</div>',
            unsafe_allow_html=True,
        )

    if not st.session_state.get("auth_token") or not st.session_state.get("student"):
        with st.sidebar:
            _render_sidebar_status()
        auth_view.render_auth()
        return

    # Refresh profile once if needed
    student = st.session_state["student"]

    with st.sidebar:
        st.markdown(f"**{student['full_name']}**  \n`@{student['username']}` • {student['skill_level'].title()}")
        default_page = st.session_state.get("nav_page", "Dashboard")
        idx = NAV_PAGES.index(default_page) if default_page in NAV_PAGES else 0
        page = st.radio("Navigation", NAV_PAGES, index=idx, label_visibility="collapsed")
        st.session_state["nav_page"] = page

        if st.button("Log Out", use_container_width=True):
            for k in ["auth_token", "student", "active_session_id", "chat_messages", "last_tutor_meta", "active_quiz", "last_quiz_result"]:
                st.session_state.pop(k, None)
            st.rerun()

        _render_sidebar_status()

    if page == "Dashboard":
        dashboard_view.render_dashboard()
    elif page == "AI Tutor Chat":
        tutor_view.render_tutor()
    elif page == "Code Editor":
        editor_view.render_editor()
    elif page == "Practice & Quizzes":
        quiz_view.render_quizzes()
    elif page == "Learning Progress":
        progress_view.render_progress()
    elif page == "My Memory":
        memory_view.render_memory()
    elif page == "Settings":
        settings_view.render_settings()


if __name__ == "__main__":
    main()
