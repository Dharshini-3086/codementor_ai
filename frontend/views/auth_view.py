"""Login / Register view."""

from __future__ import annotations

import streamlit as st

from frontend import api_client


def render_auth() -> None:
    st.markdown(
        """
        <div class="cm-hero">
            <h1>CodeMentor AI</h1>
            <p>Intelligent Programming Tutor with <strong>Persistent 3-Layer Long-Term Memory</strong> —
            supporting Python, Java, C, C++, and JavaScript.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_left, col_right = st.columns([1.15, 1], gap="large")
    with col_left:
        tab_login, tab_reg = st.tabs(["Sign In", "Create Student Account"])

        with tab_login:
            with st.form("login_form"):
                ident = st.text_input("Username or Email", placeholder="alex_coder")
                password = st.text_input("Password", type="password", placeholder="••••••••")
                submitted = st.form_submit_button("Sign In", use_container_width=True, type="primary")
                if submitted:
                    if not ident or not password:
                        st.error("Please enter both your username/email and password.")
                    else:
                        try:
                            data = api_client.login(ident, password)
                            st.session_state["auth_token"] = data["access_token"]
                            st.session_state["student"] = data["student"]
                            st.session_state["nav_page"] = "Dashboard"
                            st.session_state.pop("active_session_id", None)
                            st.session_state.pop("chat_messages", None)
                            st.success(f"Welcome back, {data['student']['full_name']}!")
                            st.rerun()
                        except api_client.APIError as exc:
                            st.error(exc.args[0])

        with tab_reg:
            with st.form("register_form"):
                full_name = st.text_input("Full Name", placeholder="Alex Rivera")
                username = st.text_input("Username", placeholder="alex_rivera")
                email = st.text_input("Email", placeholder="alex@example.com")
                password = st.text_input("Password (min 8 characters)", type="password")
                c1, c2 = st.columns(2)
                with c1:
                    level = st.selectbox("Current Level", ["beginner", "intermediate", "advanced"])
                with c2:
                    pref_lang = st.selectbox("Starting Language", ["python", "java", "c", "cpp", "javascript"])
                style = st.selectbox("Preferred Explanation Style", ["simple", "balanced", "concise"])
                reg_submit = st.form_submit_button("Create Account", use_container_width=True, type="primary")
                if reg_submit:
                    if not full_name or not username or not email or len(password) < 8:
                        st.error("Fill all fields and choose a password of at least 8 characters.")
                    else:
                        try:
                            data = api_client.register(
                                {
                                    "full_name": full_name,
                                    "username": username,
                                    "email": email,
                                    "password": password,
                                    "skill_level": level,
                                    "explanation_style": style,
                                    "preferred_language": pref_lang,
                                }
                            )
                            st.session_state["auth_token"] = data["access_token"]
                            st.session_state["student"] = data["student"]
                            st.session_state["nav_page"] = "Dashboard"
                            st.success("Account created! Loading your personalized workspace...")
                            st.rerun()
                        except api_client.APIError as exc:
                            st.error(exc.args[0])

    with col_right:
        st.markdown(
            """
            <div class="cm-card">
                <h4>3-Layer Long-Term Memory</h4>
                <p>Short-term session context, episodic learning events, and evidence-weighted semantic mastery profiles — strictly isolated per student and persisted across logins.</p>
            </div>
            <div class="cm-card">
                <h4>5 Languages, 60 Structured Topics</h4>
                <p>Complete guided paths for <strong>Python, Java, C, C++, and JavaScript</strong> with RAG-grounded lessons from ChromaDB.</p>
            </div>
            <div class="cm-card">
                <h4>Adaptive Quizzes & Sandboxed Execution</h4>
                <p>Targeted MCQs, output prediction, bug spotting, and MBPP/HumanEval-style coding challenges evaluated via Judge0 or isolated Docker sandbox.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
