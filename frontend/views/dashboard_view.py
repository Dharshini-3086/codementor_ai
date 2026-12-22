"""Personalized Learning Dashboard view."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend import api_client
from frontend.styles import badge_html


def _kpi(label: str, value: str) -> None:
    st.markdown(
        f'<div class="cm-kpi"><div class="cm-kpi-label">{label}</div><div class="cm-kpi-value">{value}</div></div>',
        unsafe_allow_html=True,
    )


def render_dashboard() -> None:
    student = st.session_state["student"]
    st.markdown(
        f"""
        <div class="cm-hero">
            <h1>Welcome back, {student['full_name']}</h1>
            <p>Level: <strong>{student['skill_level'].title()}</strong> &nbsp;|&nbsp;
            Style: <strong>{student['explanation_style'].title()}</strong> &nbsp;|&nbsp;
            Focus: <strong>{student['preferred_language'].upper()}</strong></p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    try:
        summary = api_client.dashboard_summary()
        progress = api_client.dashboard_progress()
    except api_client.APIError as exc:
        st.error(exc.args[0])
        return

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        _kpi("Sessions", str(summary["total_sessions"]))
    with c2:
        _kpi("Languages", str(summary["languages_studied_count"]))
    with c3:
        _kpi("Completed", str(summary["topics_completed_count"]))
    with c4:
        _kpi("Needs Work", str(summary["topics_needing_improvement_count"]))
    with c5:
        _kpi("Avg Quiz", f"{summary['average_quiz_score']:.0f}%")

    st.markdown("")
    left, right = st.columns([1.35, 1], gap="large")

    with left:
        st.subheader("Language Mastery Progress")
        lang_df = pd.DataFrame(
            [
                {
                    "Language": l["language_name"],
                    "Avg Mastery (%)": l["avg_mastery"],
                    "Topics Mastered": l["mastered_topics"],
                    "Total Topics": l["total_topics"],
                }
                for l in progress.get("languages", [])
            ]
        )
        if not lang_df.empty:
            fig = px.bar(
                lang_df,
                x="Language",
                y="Avg Mastery (%)",
                text="Avg Mastery (%)",
                color="Avg Mastery (%)",
                color_continuous_scale="Blues",
                range_y=[0, 100],
            )
            fig.update_layout(height=280, margin=dict(l=10, r=10, t=15, b=10), coloraxis_showscale=False)
            fig.update_traces(texttemplate="%{text:.0f}%", textposition="outside")
            st.plotly_chart(fig, use_container_width=True)

        st.subheader("Recent Quiz Scores")
        scores = summary.get("recent_quiz_scores", [])
        if scores:
            sdf = pd.DataFrame(scores)
            sdf["attempt"] = range(len(sdf), 0, -1)
            sdf = sdf.sort_values("attempt")
            fig2 = px.line(
                sdf,
                x="attempt",
                y="score_percent",
                color="language_slug",
                markers=True,
                range_y=[0, 105],
                labels={"attempt": "Attempt #", "score_percent": "Score (%)", "language_slug": "Language"},
            )
            fig2.update_layout(height=240, margin=dict(l=10, r=10, t=15, b=10))
            st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("No quiz scores yet. Take an adaptive quiz to start tracking your score curve!")

    with right:
        h_col, b_col = st.columns([3, 1.3])
        with h_col:
            st.subheader("AI Recommendations")
        with b_col:
            if st.button("Refresh", key="refresh_recs_btn", use_container_width=True):
                api_client.refresh_recommendations(student["preferred_language"])
                st.rerun()

        for rec in summary.get("recommendations", []):
            variant = "weak" if rec["rec_type"] == "revision" else "emerging" if rec["rec_type"] == "practice" else "strong"
            st.markdown(
                f"""
                <div class="cm-card">
                    {badge_html(rec['rec_type'].replace('_', ' ').title(), variant)}
                    {badge_html(rec['difficulty'].title(), 'neutral')}
                    <h4 style="margin-top:0.35rem;">{rec['title']}</h4>
                    <p>{rec['reason']}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.subheader("Recent Learning Activity")
        events = summary.get("recent_activity", [])
        if events:
            for ev in events[:6]:
                lang_badge = badge_html((ev.get("language_slug") or "gen").upper(), "neutral")
                score_txt = f" • <strong>{ev['evidence_score']:.0f}%</strong>" if ev.get("evidence_score") is not None else ""
                st.markdown(
                    f'<div class="cm-card" style="padding:0.7rem 0.9rem;">{lang_badge}'
                    f'<span style="font-size:0.75rem;color:#64748b;">{ev["event_type"]}{score_txt}</span>'
                    f'<p style="margin-top:0.25rem;">{ev["summary"]}</p></div>',
                    unsafe_allow_html=True,
                )
        else:
            st.info("Start chatting with the AI Tutor or solve a coding challenge to populate your timeline.")
