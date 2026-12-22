"""Learning Progress view with per-language curriculum matrix and charts."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend import api_client
from frontend.styles import badge_html


def render_progress() -> None:
    st.title("Learning Progress")

    try:
        prog = api_client.dashboard_progress()
        summary = api_client.dashboard_summary()
    except api_client.APIError as exc:
        st.error(exc.args[0])
        return

    langs = prog.get("languages", [])
    if not langs:
        st.info("No languages available yet.")
        return

    summary_df = pd.DataFrame(
        [
            {
                "Language": l["language_name"],
                "Completion (%)": l["completion_percent"],
                "Avg Mastery (%)": l["avg_mastery"],
                "Practiced": l["practiced_topics"],
                "Mastered": l["mastered_topics"],
                "Total": l["total_topics"],
            }
            for l in langs
        ]
    )

    c1, c2 = st.columns([1.2, 1])
    with c1:
        fig = px.bar(
            summary_df,
            x="Language",
            y=["Completion (%)", "Avg Mastery (%)"],
            barmode="group",
            range_y=[0, 100],
            title="Completion vs Mastery by Language",
        )
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)
    with c2:
        st.dataframe(summary_df, use_container_width=True, hide_index=True)

    st.subheader("Topic-by-Topic Mastery Map")
    tabs = st.tabs([l["language_name"] for l in langs])
    for tab, lang in zip(tabs, langs):
        with tab:
            for t in lang["topics"]:
                st_name = t["status"]
                badge_var = st_name if st_name in ("strong", "weak", "improving", "emerging") else "neutral"
                col_a, col_b, col_c = st.columns([2.2, 2.2, 1])
                with col_a:
                    st.markdown(f"**{t['order_index']}. {t['title']}**  \n{badge_html(st_name.replace('_', ' ').title(), badge_var)} {badge_html(t['difficulty'].title(), 'neutral')}", unsafe_allow_html=True)
                with col_b:
                    st.progress(min(100, int(round(t["mastery_score"]))) / 100.0, text=f"{t['mastery_score']:.0f}% mastery")
                with col_c:
                    st.caption(f"{t['evidence_count']} check-ins")

    if summary.get("recent_quiz_scores"):
        st.subheader("Quiz Performance History")
        qdf = pd.DataFrame(summary["recent_quiz_scores"])
        fig_q = px.scatter(
            qdf,
            x="created_at",
            y="score_percent",
            color="language_slug",
            hover_data=["topic_title", "difficulty"],
            range_y=[0, 105],
            labels={"created_at": "Date", "score_percent": "Score (%)", "language_slug": "Language"},
        )
        fig_q.update_layout(height=280, margin=dict(l=10, r=10, t=20, b=10))
        st.plotly_chart(fig_q, use_container_width=True)
