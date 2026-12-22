"""Adaptive Practice & Quizzes view."""

from __future__ import annotations

import time

import streamlit as st

from frontend import api_client
from frontend.styles import badge_html


def render_quizzes() -> None:
    st.title("Adaptive Practice & Quizzes")
    student = st.session_state["student"]

    try:
        languages = api_client.list_languages()
    except api_client.APIError as exc:
        st.error(exc.args[0])
        return

    lang_slugs = [l["slug"] for l in languages]
    lang_names = {l["slug"]: l["name"] for l in languages}
    def_idx = lang_slugs.index(student["preferred_language"]) if student["preferred_language"] in lang_slugs else 0

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([1.2, 1.8, 1.1, 0.9])
        with c1:
            sel_lang = st.selectbox("Language", lang_slugs, index=def_idx, format_func=lambda s: lang_names.get(s, s))
        try:
            topics = api_client.list_topics(sel_lang)
        except api_client.APIError:
            topics = []
        t_opts = [None] + [t["slug"] for t in topics]
        t_labels = {None: "Adaptive (weakest topic)"} | {t["slug"]: f"{t['order_index']}. {t['title']}" for t in topics}
        with c2:
            sel_topic = st.selectbox("Topic", t_opts, format_func=lambda s: t_labels.get(s, str(s)))
        with c3:
            sel_diff = st.selectbox("Difficulty", [None, "beginner", "intermediate", "advanced"], format_func=lambda s: "Auto" if s is None else s.title())
        with c4:
            num_q = st.number_input("Questions", min_value=1, max_value=10, value=3)

        q_types = st.multiselect(
            "Question Types",
            ["mcq", "predict_output", "find_error"],
            default=["mcq", "predict_output", "find_error"],
        )
        gen_btn = st.button("Generate Adaptive Quiz", type="primary")

    if gen_btn:
        if not q_types:
            st.warning("Select at least one question type.")
        else:
            with st.spinner("Building personalized quiz from curated bank & AI..."):
                try:
                    quiz = api_client.generate_quiz(
                        {
                            "language_slug": sel_lang,
                            "topic_slug": sel_topic,
                            "difficulty": sel_diff,
                            "num_questions": int(num_q),
                            "question_types": q_types,
                            "use_ai_generation": True,
                        }
                    )
                    st.session_state["active_quiz"] = quiz
                    st.session_state["quiz_start_ts"] = time.time()
                    st.session_state.pop("last_quiz_result", None)
                except api_client.APIError as exc:
                    st.error(exc.args[0])

    quiz = st.session_state.get("active_quiz")
    if quiz and quiz.get("questions"):
        st.markdown(
            f"### {quiz['language_name']} — {quiz['topic_title']} "
            f"({quiz['difficulty'].title()}, {len(quiz['questions'])} questions)"
        )
        if quiz.get("ai_generated_count", 0) > 0:
            st.caption(f"Includes {quiz['ai_generated_count']} fresh AI-generated question(s).")

        with st.form("quiz_submit_form"):
            answers = []
            for idx, q in enumerate(quiz["questions"], start=1):
                st.markdown(
                    f"**Q{idx}. {q['title']}** &nbsp; "
                    f"{badge_html(q['question_type'].replace('_', ' ').title(), 'emerging')} "
                    f"{badge_html(q['difficulty'].title(), 'neutral')}",
                    unsafe_allow_html=True,
                )
                st.write(q["prompt"])
                if q.get("code_snippet"):
                    st.code(q["code_snippet"], language=quiz["language_slug"])
                if q.get("hints"):
                    st.caption(f"💡 Hint: {q['hints'][0]}")
                choice = st.radio(
                    f"Select answer for Q{idx}",
                    q["options"],
                    key=f"quiz_q_{q['id']}",
                    label_visibility="collapsed",
                )
                answers.append({"question_id": q["id"], "student_answer": choice})
                st.divider()

            submitted = st.form_submit_button("Submit Quiz & Update Memory", type="primary", use_container_width=True)
            if submitted:
                elapsed = int(time.time() - st.session_state.get("quiz_start_ts", time.time()))
                try:
                    res = api_client.submit_quiz(
                        {
                            "language_slug": quiz["language_slug"],
                            "topic_slug": quiz["topic_slug"],
                            "difficulty": quiz["difficulty"],
                            "answers": answers,
                            "duration_seconds": elapsed,
                        }
                    )
                    st.session_state["last_quiz_result"] = res
                    st.session_state.pop("active_quiz", None)
                    st.rerun()
                except api_client.APIError as exc:
                    st.error(exc.args[0])

    result = st.session_state.get("last_quiz_result")
    if result:
        score = result["score_percent"]
        if score >= 80:
            st.success(f"Score: {result['correct_answers']}/{result['total_questions']} ({score:.0f}%) — {result['feedback']}")
        elif score >= 60:
            st.info(f"Score: {result['correct_answers']}/{result['total_questions']} ({score:.0f}%) — {result['feedback']}")
        else:
            st.warning(f"Score: {result['correct_answers']}/{result['total_questions']} ({score:.0f}%) — {result['feedback']}")

        mu = result.get("memory_update", {})
        if mu:
            st.markdown(
                f'<div class="cm-card"><h4>Long-Term Memory Updated</h4>'
                f'{badge_html(mu["status"].title(), mu["status"] if mu["status"] in ("strong","weak","improving","emerging") else "neutral")}'
                f'<p style="margin-top:0.35rem;">{mu["statement"]} (Confidence: {mu["confidence"]:.0%})</p></div>',
                unsafe_allow_html=True,
            )

        for d in result.get("details", []):
            icon = "✅" if d["is_correct"] else "❌"
            with st.expander(f"{icon} {d['title']}"):
                st.markdown(f"- **Your answer:** `{d['student_answer']}`")
                st.markdown(f"- **Correct answer:** `{d['correct_answer']}`")
                if d.get("explanation"):
                    st.markdown(f"- **Explanation:** {d['explanation']}")

    st.subheader("Past Quiz Attempts")
    try:
        attempts = api_client.list_quiz_attempts(15)
        if attempts:
            for a in attempts:
                st.markdown(
                    f"- **{a['language_name']} — {a['topic_title']}** ({a['difficulty']}): "
                    f"**{a['correct_answers']}/{a['total_questions']} ({a['score_percent']:.0f}%)**"
                )
        else:
            st.caption("No completed quizzes yet.")
    except api_client.APIError:
        pass
