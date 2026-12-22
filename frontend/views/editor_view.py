"""Interactive Sandboxed Code Editor & Evaluation view."""

from __future__ import annotations

import streamlit as st

from frontend import api_client
from frontend.styles import badge_html


def render_editor() -> None:
    st.title("Interactive Code Editor")
    student = st.session_state["student"]

    try:
        languages = api_client.list_languages()
    except api_client.APIError as exc:
        st.error(exc.args[0])
        return

    lang_slugs = [l["slug"] for l in languages]
    lang_map = {l["slug"]: l for l in languages}
    def_idx = lang_slugs.index(student["preferred_language"]) if student["preferred_language"] in lang_slugs else 0

    c1, c2 = st.columns([1.2, 2.5])
    with c1:
        sel_lang = st.selectbox("Programming Language", lang_slugs, index=def_idx, format_func=lambda s: lang_map[s]["name"])

    try:
        exercises = api_client.list_exercises(sel_lang)
    except api_client.APIError:
        exercises = []

    ex_opts = [None] + [e["id"] for e in exercises]
    ex_labels = {None: "Free Sandbox Mode"} | {
        e["id"]: f"[{e['difficulty'].title()}] {e['title']} ({e['source']})" for e in exercises
    }
    with c2:
        sel_ex_id = st.selectbox("Coding Exercise (optional)", ex_opts, format_func=lambda x: ex_labels.get(x, str(x)))

    selected_ex = next((e for e in exercises if e["id"] == sel_ex_id), None)

    editor_key = f"code_{sel_lang}_{sel_ex_id}"
    if editor_key not in st.session_state:
        st.session_state[editor_key] = (
            selected_ex["starter_code"] if selected_ex else lang_map[sel_lang]["starter_code"]
        )

    if selected_ex:
        st.markdown(
            f"""
            <div class="cm-card">
                {badge_html(selected_ex['topic_title'], 'emerging')}
                {badge_html(selected_ex['difficulty'].title(), 'neutral')}
                {badge_html(f"{selected_ex['test_case_count']} test cases", 'neutral')}
                <h4 style="margin-top:0.35rem;">{selected_ex['title']}</h4>
                <p>{selected_ex['prompt']}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if selected_ex.get("hints"):
            with st.expander("Need a hint before solving?"):
                for i, h in enumerate(selected_ex["hints"], start=1):
                    st.markdown(f"**Hint {i}:** {h}")

    code = st.text_area(
        f"Source Code ({lang_map[sel_lang]['file_extension']})",
        value=st.session_state[editor_key],
        height=290,
        key=f"ta_{editor_key}",
    )
    st.session_state[editor_key] = code
    stdin_val = st.text_area("Standard Input (stdin, optional)", height=85, placeholder="Enter custom input here...")

    b_run, b_sub, b_reset = st.columns([1.1, 1.3, 0.8])
    with b_run:
        run_clicked = st.button("▶ Run Code", use_container_width=True)
    with b_sub:
        sub_clicked = st.button("✓ Submit & Evaluate", type="primary", use_container_width=True)
    with b_reset:
        if st.button("Reset", use_container_width=True):
            st.session_state[editor_key] = (
                selected_ex["starter_code"] if selected_ex else lang_map[sel_lang]["starter_code"]
            )
            st.rerun()

    if run_clicked:
        with st.spinner("Executing in isolated sandbox..."):
            try:
                res = api_client.run_code(sel_lang, code, stdin_val)
                st.session_state["last_code_run"] = res
            except api_client.APIError as exc:
                st.error(exc.args[0])

    if sub_clicked:
        with st.spinner("Running test cases and updating your learning memory..."):
            try:
                res = api_client.submit_code(
                    language_slug=sel_lang,
                    source_code=code,
                    question_id=sel_ex_id,
                    topic_slug=selected_ex["topic_slug"] if selected_ex else None,
                    stdin=stdin_val,
                )
                st.session_state["last_code_submit"] = res
            except api_client.APIError as exc:
                st.error(exc.args[0])

    # Render Run Result
    if "last_code_run" in st.session_state:
        r = st.session_state["last_code_run"]
        st.subheader("Execution Output")
        if not r.get("configured", True):
            st.warning(r.get("message") or "Sandbox execution service is not configured.")
        elif r["status"] == "passed":
            st.success(f"Completed cleanly ({r.get('execution_time_ms') or 0:.0f} ms, {r.get('memory_kb') or 0} KB)")
        else:
            st.error(f"Status: {r['status']} — {r.get('error_type') or r.get('message') or ''}")
        if r.get("stdout"):
            st.markdown("**stdout**")
            st.code(r["stdout"], language="text")
        if r.get("compile_output"):
            st.markdown("**Compiler Output**")
            st.code(r["compile_output"], language="text")
        if r.get("stderr"):
            st.markdown("**stderr**")
            st.code(r["stderr"], language="text")

    # Render Submission Evaluation Result
    if "last_code_submit" in st.session_state:
        s = st.session_state["last_code_submit"]
        st.subheader("Submission Evaluation")
        if s["status"] == "not_configured":
            st.warning(s["ai_feedback"])
        elif s["passed"]:
            st.success(f"PASSED! Score: {s['score_percent']:.0f}% — {s['ai_feedback']}")
        else:
            st.error(f"Status: {s['status']} ({s['score_percent']:.0f}%) — Error: {s.get('error_type') or 'LogicError'}")
            st.info(s["ai_feedback"])

        if s.get("test_results_json"):
            for tc in s["test_results_json"]:
                icon = "✅" if tc["passed"] else "❌"
                with st.expander(f"{icon} Test Case {tc['case']} ({tc['status']})"):
                    st.code(f"stdin:    {tc['stdin']}\nexpected: {tc['expected_output']}\nactual:   {tc['actual_output']}", language="text")
                    if tc.get("stderr") or tc.get("compile_output"):
                        st.code(tc.get("compile_output") or tc.get("stderr"), language="text")

    # Recent submissions history
    with st.expander("Recent Submissions History"):
        try:
            subs = api_client.list_submissions(10)
            if subs:
                for sub in subs:
                    st.markdown(
                        f"- **{sub['language_slug'].upper()}** `{sub.get('topic_slug') or 'sandbox'}` — "
                        f"`{sub['status']}` ({sub['score_percent']:.0f}%) "
                        f"{'• ' + sub['error_type'] if sub.get('error_type') else ''}"
                    )
            else:
                st.caption("No submissions recorded yet.")
        except api_client.APIError:
            pass
