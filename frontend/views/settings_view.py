"""Settings & Live System Integration Status view."""

from __future__ import annotations

import streamlit as st

from frontend import api_client
from frontend.styles import badge_html


def render_settings() -> None:
    st.title("Settings & System Status")
    student = st.session_state["student"]

    col_profile, col_status = st.columns([1.2, 1], gap="large")

    with col_profile:
        st.subheader("Learning Profile")
        with st.form("settings_form"):
            full_name = st.text_input("Full Name", value=student["full_name"])
            levels = ["beginner", "intermediate", "advanced"]
            styles = ["simple", "balanced", "concise"]
            langs = ["python", "java", "c", "cpp", "javascript"]
            skill_level = st.selectbox("Skill Level", levels, index=levels.index(student["skill_level"]) if student["skill_level"] in levels else 0)
            exp_style = st.selectbox("Explanation Style", styles, index=styles.index(student["explanation_style"]) if student["explanation_style"] in styles else 0)
            pref_lang = st.selectbox("Preferred Language", langs, index=langs.index(student["preferred_language"]) if student["preferred_language"] in langs else 0)
            daily_goal = st.slider("Daily Goal (minutes)", min_value=5, max_value=180, value=int(student.get("daily_goal_minutes", 30)), step=5)
            save = st.form_submit_button("Save Preferences", type="primary", use_container_width=True)
            if save:
                try:
                    updated = api_client.update_settings(
                        {
                            "full_name": full_name,
                            "skill_level": skill_level,
                            "explanation_style": exp_style,
                            "preferred_language": pref_lang,
                            "daily_goal_minutes": daily_goal,
                        }
                    )
                    st.session_state["student"] = updated
                    st.success("Preferences updated successfully!")
                except api_client.APIError as exc:
                    st.error(exc.args[0])

    with col_status:
        st.subheader("Live Integration Health")
        try:
            h = api_client.health()
            db = h["database"]
            ch = h["chromadb"]
            llm = h["llm"]
            ce = h["code_execution"]

            st.markdown(
                f"""
                <div class="cm-card">
                    <h4>Database ({db['dialect']}) {badge_html('Connected' if db['connected'] else 'Error', 'strong' if db['connected'] else 'weak')}</h4>
                    <p>{db['error'] or 'Active SQLAlchemy connection.'}</p>
                </div>
                <div class="cm-card">
                    <h4>ChromaDB Vector Store {badge_html('Connected' if ch['connected'] else 'Error', 'strong' if ch['connected'] else 'weak')}</h4>
                    <p>KB chunks: <strong>{ch['kb_chunks']}</strong> | Memory vectors: <strong>{ch['memory_vectors']}</strong><br/>Embeddings: <code>{ch['embedding_model']}</code></p>
                </div>
                <div class="cm-card">
                    <h4>LLM API {badge_html('Configured' if llm['configured'] else 'Needs .env Key', 'strong' if llm['configured'] else 'improving')}</h4>
                    <p>{f"Provider: <strong>{llm['provider']}</strong> / Model: <code>{llm['model']}</code>" if llm['configured'] else "Set <code>OPENAI_API_KEY</code>, <code>GEMINI_API_KEY</code>, <code>GROQ_API_KEY</code>, or <code>LLM_BASE_URL</code> in <code>.env</code>."}</p>
                </div>
                <div class="cm-card">
                    <h4>Code Sandbox ({ce['provider']}) {badge_html('Configured' if ce['configured'] else 'Needs .env Setup', 'strong' if ce['configured'] else 'improving')}</h4>
                    <p>{f"Isolated execution active (network disabled)." if ce['configured'] else "Set <code>JUDGE0_URL</code> (and API key if RapidAPI) or <code>CODE_EXEC_PROVIDER=docker</code> in <code>.env</code>. Arbitrary student code is never run on the server."}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        except api_client.APIError as exc:
            st.error(exc.args[0])
