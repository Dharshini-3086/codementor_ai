"""Code execution, test-case evaluation, error explanation, and memory updates."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.ai.code_runner import execute_code_sandboxed
from backend.ai.llm import extract_text_content, get_chat_model
from backend.ai.memory import save_learning_event, update_semantic_memory
from backend.models import CodingSubmission, ProgrammingLanguage, ProgrammingTopic, Question
from backend.services.analytics_service import refresh_recommendations


def _normalize_output(text: str) -> str:
    return "\n".join(line.rstrip() for line in (text or "").replace("\r\n", "\n").strip().splitlines())


def _generate_error_feedback(
    language_name: str,
    topic_title: str,
    source_code: str,
    status: str,
    error_type: Optional[str],
    stderr: str,
    compile_output: str,
    failed_case: Optional[dict[str, Any]] = None,
) -> str:
    if status == "passed":
        return f"All checks passed cleanly! Great work on {language_name} {topic_title}."
    if status == "not_configured":
        return (
            "Secure code execution is not configured yet (set JUDGE0_URL in .env or enable Docker sandbox). "
            "Your submission was saved safely without running untrusted code on the main server."
        )

    llm = get_chat_model(temperature=0.25, timeout=25.0, max_retries=1)
    error_blob = (compile_output or stderr or "").strip()
    if llm is not None:
        case_info = f"\nFailed test case: {failed_case}" if failed_case else ""
        prompt = f"""You are CodeMentor AI, a friendly programming tutor.
A student submitted {language_name} code for topic '{topic_title}' and got status '{status}' ({error_type or 'LogicError'}).
Give a concise, encouraging explanation of WHAT went wrong and a HINT to fix it WITHOUT giving away the full copy-paste solution.

Code:
```{language_name.lower()}
{source_code[:2500]}
```
Error output:
{error_blob[:1200]}{case_info}"""
        try:
            resp = llm.invoke(prompt)
            return extract_text_content(resp.content)
        except Exception:
            pass

    # Honest diagnostic feedback when LLM is unavailable
    if error_blob:
        return f"Detected {error_type or status} in {language_name} ({topic_title}): {error_blob[:400]}"
    if failed_case:
        return (
            f"Test case mismatch on {language_name} {topic_title}: "
            f"expected `{failed_case.get('expected_output')}` but got `{failed_case.get('actual_output')}`. "
            f"Double-check boundary conditions, formatting, and loop ranges."
        )
    return f"Detected {error_type or status} in {language_name}: Check your syntax and logic."


def evaluate_and_save_submission(
    db: Session,
    student_id: int,
    language_slug: str,
    source_code: str,
    question_id: Optional[int] = None,
    topic_slug: Optional[str] = None,
    stdin: str = "",
) -> CodingSubmission:
    lang = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.slug == language_slug.lower())).scalar_one_or_none()
    if not lang:
        raise ValueError(f"Unsupported language: {language_slug}")

    question: Optional[Question] = None
    topic: Optional[ProgrammingTopic] = None
    if question_id is not None:
        question = db.get(Question, question_id)
        if question:
            topic = db.get(ProgrammingTopic, question.topic_id)
    if topic is None and topic_slug:
        topic = db.execute(
            select(ProgrammingTopic).where(
                ProgrammingTopic.language_id == lang.id,
                ProgrammingTopic.slug == topic_slug.lower(),
            )
        ).scalar_one_or_none()

    topic_label = topic.title if topic else lang.name
    test_cases = (question.test_cases if question else None) or []

    test_results: list[dict[str, Any]] = []
    stdout = stderr = compile_output = ""
    exec_time_ms: Optional[float] = None
    memory_kb: Optional[int] = None
    error_type: Optional[str] = None
    status = "error"
    passed = False
    score_percent = 0.0
    first_failed: Optional[dict[str, Any]] = None

    if test_cases:
        passed_count = 0
        for idx, tc in enumerate(test_cases, start=1):
            res = execute_code_sandboxed(lang.slug, source_code, tc.get("stdin", ""))
            if not res.get("configured", True):
                status = "not_configured"
                error_type = None
                stdout = ""
                stderr = res.get("message", "")
                test_results = []
                break

            actual = _normalize_output(res.get("stdout", ""))
            expected = _normalize_output(tc.get("expected_output", ""))
            tc_ok = res["status"] == "passed" and actual == expected
            if tc_ok:
                passed_count += 1
            elif first_failed is None:
                first_failed = {
                    "case": idx,
                    "stdin": tc.get("stdin", "").strip(),
                    "expected_output": expected,
                    "actual_output": actual,
                    "status": res["status"],
                }

            test_results.append(
                {
                    "case": idx,
                    "stdin": tc.get("stdin", "").strip(),
                    "expected_output": expected,
                    "actual_output": actual,
                    "passed": tc_ok,
                    "status": res["status"],
                    "stderr": res.get("stderr", ""),
                    "compile_output": res.get("compile_output", ""),
                }
            )
            stdout = res.get("stdout", "") or stdout
            stderr = res.get("stderr", "") or stderr
            compile_output = res.get("compile_output", "") or compile_output
            if res.get("execution_time_ms") is not None:
                exec_time_ms = max(exec_time_ms or 0.0, res["execution_time_ms"])
            if res.get("memory_kb") is not None:
                memory_kb = max(memory_kb or 0, res["memory_kb"])
            if res.get("error_type") and not error_type:
                error_type = res["error_type"]

            # Stop early on compile error or timeout
            if res["status"] in ("compile_error", "timeout"):
                status = res["status"]
                break

        if status != "not_configured":
            score_percent = round((passed_count / len(test_cases)) * 100.0, 1)
            passed = passed_count == len(test_cases)
            if passed:
                status = "passed"
            elif status not in ("compile_error", "timeout"):
                status = "failed"
                error_type = error_type or "LogicError"
    else:
        res = execute_code_sandboxed(lang.slug, source_code, stdin)
        if not res.get("configured", True):
            status = "not_configured"
            stderr = res.get("message", "")
        else:
            status = res["status"]
            stdout = res.get("stdout", "")
            stderr = res.get("stderr", "")
            compile_output = res.get("compile_output", "")
            exec_time_ms = res.get("execution_time_ms")
            memory_kb = res.get("memory_kb")
            error_type = res.get("error_type")
            passed = status == "passed"
            score_percent = 100.0 if passed else 0.0

    ai_feedback = _generate_error_feedback(
        lang.name, topic_label, source_code, status, error_type, stderr, compile_output, first_failed
    )

    sub = CodingSubmission(
        student_id=student_id,
        language_id=lang.id,
        topic_id=topic.id if topic else None,
        question_id=question.id if question else None,
        source_code=source_code,
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
        compile_output=compile_output,
        status=status,
        passed=passed,
        score_percent=score_percent,
        execution_time_ms=exec_time_ms,
        memory_kb=memory_kb,
        error_type=error_type,
        ai_feedback=ai_feedback,
        test_results_json=test_results,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)

    # Record learning evidence ONLY when code was actually executed in sandbox
    if status != "not_configured":
        t_slug = topic.slug if topic else "general"
        ex_name = question.title if question else f"{lang.name} code exercise"
        if passed:
            save_learning_event(
                db=db,
                student_id=student_id,
                event_type="exercise_passed",
                summary=f"Successfully completed '{ex_name}' in {lang.name} ({score_percent:.0f}%).",
                language_slug=lang.slug,
                topic_slug=t_slug,
                evidence_score=score_percent,
                importance=0.78,
                metadata={"submission_id": sub.id, "question_id": question_id},
                dedup_window_minutes=0,
            )
        else:
            save_learning_event(
                db=db,
                student_id=student_id,
                event_type="exercise_failed",
                summary=f"Encountered {error_type or status} on '{ex_name}' in {lang.name} ({score_percent:.0f}%).",
                language_slug=lang.slug,
                topic_slug=t_slug,
                evidence_score=score_percent,
                importance=0.72,
                metadata={"submission_id": sub.id, "error_type": error_type},
                dedup_window_minutes=0,
            )
        if topic is not None:
            update_semantic_memory(
                db=db,
                student_id=student_id,
                language_slug=lang.slug,
                topic_slug=topic.slug,
                observed_score=score_percent,
                reason=f"Code submission '{ex_name}': {status} ({score_percent:.0f}%)",
            )
            refresh_recommendations(db, student_id, focus_language=lang.slug)

    return sub
