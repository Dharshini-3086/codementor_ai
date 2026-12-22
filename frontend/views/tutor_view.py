"""AI Tutor Chat view with persistent sessions, memory & RAG transparency, and follow-ups."""

from __future__ import annotations

import streamlit as st

from frontend import api_client
from frontend.styles import badge_html


def render_tutor() -> None:
    st.title("AI Programming Tutor")
    student = st.session_state["student"]

    try:
        languages = api_client.list_languages()
        sessions = api_client.list_sessions()
    except api_client.APIError as exc:
        st.error(exc.args[0])
        return

    lang_slugs = [l["slug"] for l in languages]
    lang_names = {l["slug"]: l["name"] for l in languages}
    default_idx = lang_slugs.index(student["preferred_language"]) if student["preferred_language"] in lang_slugs else 0

    c_lang, c_topic, c_sess, c_new = st.columns([1.2, 1.8, 2.2, 0.9])
    with c_lang:
        sel_lang = st.selectbox("Language", lang_slugs, index=default_idx, format_func=lambda s: lang_names.get(s, s))

    try:
        topics = api_client.list_topics(sel_lang)
    except api_client.APIError:
        topics = []
    topic_options = [None] + [t["slug"] for t in topics]
    topic_labels = {None: "Auto-detect topic"} | {t["slug"]: f"{t['order_index']}. {t['title']}" for t in topics}
    with c_topic:
        sel_topic = st.selectbox("Topic", topic_options, format_func=lambda s: topic_labels.get(s, str(s)))

    sess_options = [None] + [s["id"] for s in sessions]
    sess_labels = {None: "New conversation"} | {s["id"]: f"#{s['id']} — {s['title'][:36]}" for s in sessions}
    with c_sess:
        current_sess = st.session_state.get("active_session_id")
        s_idx = sess_options.index(current_sess) if current_sess in sess_options else 0
        chosen_sess = st.selectbox("History", sess_options, index=s_idx, format_func=lambda s: sess_labels.get(s, str(s)))

    with c_new:
        st.markdown("<div style='height:1.7rem'></div>", unsafe_allow_html=True)
        if st.button("+ New", use_container_width=True):
            st.session_state["active_session_id"] = None
            st.session_state["chat_messages"] = []
            st.session_state.pop("last_tutor_meta", None)
            st.rerun()

    # Load messages when switching session
    if chosen_sess != st.session_state.get("active_session_id"):
        st.session_state["active_session_id"] = chosen_sess
        if chosen_sess is not None:
            try:
                st.session_state["chat_messages"] = api_client.get_session_messages(chosen_sess)
            except api_client.APIError as exc:
                st.error(exc.args[0])
                st.session_state["chat_messages"] = []
        else:
            st.session_state["chat_messages"] = []

    messages = st.session_state.setdefault("chat_messages", [])

    # Quick suggested prompts when chat is empty
    if not messages:
        st.markdown(
            """
            <div class="cm-card">
                <h4>How I teach</h4>
                <p>I retrieve your <strong>long-term memories</strong> for the selected language, pull relevant lessons from the <strong>ChromaDB knowledge base</strong>, give progressive hints before solutions, and automatically record struggles & breakthroughs.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        starters = [
            f"Explain {sel_lang} loops simply with a line-by-line example.",
            f"I'm struggling with nested loops in {sel_lang}. Can you help?",
            f"Give me a beginner {sel_lang} coding exercise with a hint first.",
            "What are my weak topics and what should I learn next?",
        ]
        scols = st.columns(2)
        for idx, prompt in enumerate(starters):
            if scols[idx % 2].button(prompt, key=f"starter_{idx}", use_container_width=True):
                st.session_state["queued_prompt"] = prompt
                st.rerun()

    # Display conversation history (Streamlit automatically renders fenced code blocks with copy button!)
    for msg in messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            meta = msg.get("metadata_json") or {}
            if msg["role"] == "assistant" and (meta.get("tools_used") or meta.get("llm_model_used") or meta.get("used_fallback")):
                parts = []
                if meta.get("used_fallback"):
                    parts.append(badge_html("Grounded Fallback", "improving"))
                elif meta.get("llm_model_used"):
                    parts.append(badge_html(meta["llm_model_used"], "strong"))
                parts.extend(badge_html(t, "neutral") for t in (meta.get("tools_used") or [])[:5])
                st.markdown(f"<div style='margin-top:0.25rem;'>{' '.join(parts)}</div>", unsafe_allow_html=True)

    # Last turn transparency panel (Memory + RAG + Recommended Next)
    last_meta = st.session_state.get("last_tutor_meta")
    if last_meta:
        with st.expander("Agent Memory, RAG & Tool Trace (last response)", expanded=False):
            m1, m2 = st.columns(2)
            with m1:
                st.markdown("**Retrieved Long-Term Memories**")
                if last_meta.get("retrieved_memories"):
                    for rm in last_meta["retrieved_memories"]:
                        txt = rm.get("statement") or rm.get("summary") or ""
                        st.markdown(f"- `{rm['layer']}` ({rm.get('language_slug', 'gen')}): {txt}")
                else:
                    st.caption("No prior memories retrieved for this language yet.")
                if last_meta.get("saved_events"):
                    st.success("Saved episodic memory: " + " | ".join(last_meta["saved_events"]))
                if last_meta.get("memory_updates"):
                    st.info("Updated semantic memory: " + " | ".join(last_meta["memory_updates"]))
            with m2:
                st.markdown("**Retrieved RAG Resources (ChromaDB)**")
                for res in last_meta.get("retrieved_resources", []):
                    st.markdown(f"- **{res['title']}** (`{res['source_file']}`, sim `{res['score']}`)")
                rec = last_meta.get("recommended_next")
                if rec:
                    st.markdown(f"**Next Recommendation:** {rec.get('title')}")

        # Suggested follow-ups
        followups = last_meta.get("suggested_followups") or []
        if followups:
            st.caption("Suggested follow-ups:")
            fcols = st.columns(min(4, len(followups)))
            for idx, fq in enumerate(followups[:4]):
                if fcols[idx].button(fq, key=f"fup_{idx}", use_container_width=True):
                    st.session_state["queued_prompt"] = fq
                    st.rerun()

    # Handle user input (either from chat_input or queued button)
    queued = st.session_state.pop("queued_prompt", None)
    typed = st.chat_input(f"Ask your {lang_names.get(sel_lang, sel_lang)} tutor anything...")
    prompt = queued or typed

    if prompt and not st.session_state.get("_tutor_in_flight"):
        st.session_state["_tutor_in_flight"] = True
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Retrieving memory, searching knowledge base, and thinking..."):
                try:
                    resp = api_client.tutor_chat(
                        message=prompt,
                        language_slug=sel_lang,
                        topic_slug=sel_topic,
                        session_id=st.session_state.get("active_session_id"),
                    )
                    # Only commit messages to UI state once the backend confirms success
                    # so failed requests never leave ghost/duplicate bubbles behind.
                    st.session_state["active_session_id"] = resp["session_id"]
                    messages.append({"role": "user", "content": prompt, "metadata_json": {}})
                    messages.append(
                        {
                            "role": "assistant",
                            "content": resp["reply"],
                            "metadata_json": {
                                "tools_used": resp.get("tools_used", []),
                                "intent": resp.get("intent"),
                                "llm_model_used": resp.get("llm_model_used"),
                                "used_fallback": resp.get("used_fallback", False),
                            },
                        }
                    )
                    st.session_state["last_tutor_meta"] = resp
                    st.session_state["_tutor_in_flight"] = False
                    st.rerun()
                except api_client.APIError as exc:
                    st.session_state["_tutor_in_flight"] = False
                    st.error(exc.args[0])
