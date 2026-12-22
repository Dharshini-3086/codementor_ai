"""My Memory view — full transparency and deletion control over all long-term memories."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend import api_client
from frontend.styles import badge_html


def render_memory() -> None:
    st.title("My Memory")
    st.caption("Inspect, filter, and manage everything CodeMentor AI remembers about your learning journey. Memories are strictly isolated to your student account.")

    lang_filter = st.selectbox(
        "Filter by Language",
        [None, "python", "java", "c", "cpp", "javascript"],
        format_func=lambda x: "All Languages" if x is None else x.upper(),
    )

    try:
        data = api_client.memory_overview(lang_filter)
    except api_client.APIError as exc:
        st.error(exc.args[0])
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Strong Topics", len(data["strong_topics"]))
    c2.metric("Improving / Emerging", len(data["improving_topics"]))
    c3.metric("Weak Topics", len(data["weak_topics"]))
    c4.metric("Episodic Events", len(data["episodic_memories"]))

    tab_sem, tab_ep, tab_strong_weak, tab_pref = st.tabs(
        ["Semantic Profile", "Episodic Learning Events", "Strong vs Weak Topics", "Preferences"]
    )

    with tab_sem:
        sem_items = [m for m in data["semantic_memories"] if m["category"] != "preference"]
        if not sem_items:
            st.info("No semantic memories recorded yet. Chat with the tutor, take a quiz, or submit code to build your learning profile.")
        for m in sem_items:
            var = m["status"] if m["status"] in ("strong", "weak", "improving", "emerging") else "neutral"
            col_main, col_del = st.columns([6, 1])
            with col_main:
                st.markdown(
                    f"""
                    <div class="cm-card">
                        {badge_html((m.get('language_slug') or 'GEN').upper(), 'neutral')}
                        {badge_html(m['status'].title(), var)}
                        {badge_html(f"Mastery: {m['mastery_score']:.0f}%", 'neutral')}
                        {badge_html(f"Confidence: {m['confidence']:.0%}", 'neutral')}
                        <p style="margin-top:0.4rem;"><strong>{m['statement']}</strong></p>
                        <p style="font-size:0.78rem;color:#64748b;margin-top:0.2rem;">
                            Evidence: {m['evidence_count']} total (+{m['positive_evidence']} positive / -{m['negative_evidence']} negative)
                        </p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                hist = m.get("history_json") or []
                if len(hist) > 1:
                    with st.expander(f"View belief evolution ({len(hist)} updates)"):
                        hdf = pd.DataFrame(hist)
                        if "mastery" in hdf.columns:
                            hdf["step"] = range(1, len(hdf) + 1)
                            fig = px.line(hdf, x="step", y="mastery", markers=True, range_y=[0, 105], title="Mastery Score Over Time")
                            fig.update_layout(height=210, margin=dict(l=10, r=10, t=30, b=10))
                            st.plotly_chart(fig, use_container_width=True)
                        st.dataframe(hdf, use_container_width=True, hide_index=True)
            with col_del:
                if st.button("Delete", key=f"del_sem_{m['id']}", use_container_width=True):
                    api_client.delete_semantic(m["id"])
                    st.success("Memory removed.")
                    st.rerun()

    with tab_ep:
        eps = data["episodic_memories"]
        if not eps:
            st.info("No episodic learning events recorded yet.")
        for e in eps:
            col_main, col_del = st.columns([6, 1])
            with col_main:
                sc = f" • Score: {e['evidence_score']:.0f}%" if e.get("evidence_score") is not None else ""
                st.markdown(
                    f"""
                    <div class="cm-card">
                        {badge_html((e.get('language_slug') or 'GEN').upper(), 'neutral')}
                        {badge_html(e['event_type'], 'emerging')}
                        <span style="font-size:0.78rem;color:#64748b;">{e['created_at'][:19].replace('T', ' ')}{sc}</span>
                        <p style="margin-top:0.35rem;">{e['summary']}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with col_del:
                if st.button("Delete", key=f"del_ep_{e['id']}", use_container_width=True):
                    api_client.delete_episodic(e["id"])
                    st.success("Event deleted.")
                    st.rerun()

    with tab_strong_weak:
        left, right = st.columns(2)
        with left:
            st.subheader("Strong Topics")
            if data["strong_topics"]:
                for t in data["strong_topics"]:
                    st.markdown(
                        f'<div class="cm-card">{badge_html((t["language_slug"] or "").upper(), "strong")}'
                        f'<strong>{(t["topic_slug"] or "").replace("-", " ").title()}</strong> ({t["mastery_score"]:.0f}%)'
                        f'<p>{t["statement"]}</p></div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No strong topics yet — keep practicing!")
        with right:
            st.subheader("Topics Needing Practice")
            if data["weak_topics"]:
                for t in data["weak_topics"]:
                    st.markdown(
                        f'<div class="cm-card">{badge_html((t["language_slug"] or "").upper(), "weak")}'
                        f'<strong>{(t["topic_slug"] or "").replace("-", " ").title()}</strong> ({t["mastery_score"]:.0f}%)'
                        f'<p>{t["statement"]}</p></div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No weak topics flagged right now!")

    with tab_pref:
        prefs = data["preferences"]
        if not prefs:
            st.info("No explicit learning preferences saved yet. Tell the tutor e.g. 'I prefer simple step-by-step explanations'.")
        for p in prefs:
            col_main, col_del = st.columns([6, 1])
            with col_main:
                st.markdown(
                    f'<div class="cm-card">{badge_html("Preference", "preference")}'
                    f'<p style="margin-top:0.35rem;"><strong>{p["statement"]}</strong></p></div>',
                    unsafe_allow_html=True,
                )
            with col_del:
                if st.button("Delete", key=f"del_pref_{p['id']}", use_container_width=True):
                    api_client.delete_semantic(p["id"])
                    st.rerun()
