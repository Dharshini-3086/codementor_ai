"""Sandboxed code execution, coding exercise catalog, and submission evaluation endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.ai.code_runner import execute_code_sandboxed
from backend.auth import get_current_student
from backend.database import get_db
from backend.models import CodingSubmission, ProgrammingLanguage, ProgrammingTopic, Question, Student
from backend.schemas import CodeExecutionResult, CodeRunRequest, CodeSubmissionOut, CodeSubmitRequest
from backend.services.submission_service import evaluate_and_save_submission

router = APIRouter(prefix="/api/code", tags=["Code Editor"])


@router.get("/exercises")
def list_exercises(
    language_slug: Optional[str] = Query(None),
    topic_slug: Optional[str] = Query(None),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    q = select(Question).where(Question.question_type == "coding")
    if language_slug:
        lang = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.slug == language_slug.lower())).scalar_one_or_none()
        if lang:
            q = q.where(Question.language_id == lang.id)
    if topic_slug:
        topics = db.execute(select(ProgrammingTopic.id).where(ProgrammingTopic.slug == topic_slug.lower())).scalars().all()
        if topics:
            q = q.where(Question.topic_id.in_(topics))
    items = db.execute(q.order_by(Question.difficulty, Question.id)).scalars().all()
    return [
        {
            "id": ex.id,
            "external_id": ex.external_id,
            "language_slug": ex.language.slug if ex.language else "",
            "topic_slug": ex.topic.slug if ex.topic else "",
            "topic_title": ex.topic.title if ex.topic else "",
            "difficulty": ex.difficulty,
            "source": ex.source,
            "title": ex.title,
            "prompt": ex.prompt,
            "starter_code": ex.starter_code or (ex.language.starter_code if ex.language else ""),
            "hints": ex.hints or [],
            "test_case_count": len(ex.test_cases or []),
        }
        for ex in items
    ]


@router.post("/run", response_model=CodeExecutionResult)
def run_code(
    payload: CodeRunRequest,
    current_student: Student = Depends(get_current_student),
):
    res = execute_code_sandboxed(payload.language_slug, payload.source_code, payload.stdin)
    return CodeExecutionResult(**res)


@router.post("/submit", response_model=CodeSubmissionOut)
def submit_code(
    payload: CodeSubmitRequest,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    try:
        sub = evaluate_and_save_submission(
            db=db,
            student_id=current_student.id,
            language_slug=payload.language_slug,
            source_code=payload.source_code,
            question_id=payload.question_id,
            topic_slug=payload.topic_slug,
            stdin=payload.stdin,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return CodeSubmissionOut(
        id=sub.id,
        language_slug=sub.language.slug if sub.language else payload.language_slug,
        topic_slug=sub.topic.slug if sub.topic else payload.topic_slug,
        question_id=sub.question_id,
        status=sub.status,
        passed=sub.passed,
        score_percent=sub.score_percent,
        stdout=sub.stdout,
        stderr=sub.stderr,
        compile_output=sub.compile_output,
        execution_time_ms=sub.execution_time_ms,
        memory_kb=sub.memory_kb,
        error_type=sub.error_type,
        ai_feedback=sub.ai_feedback,
        test_results_json=sub.test_results_json or [],
        created_at=sub.created_at,
    )


@router.get("/submissions", response_model=list[CodeSubmissionOut])
def list_submissions(
    limit: int = Query(20, ge=1, le=100),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(CodingSubmission)
        .where(CodingSubmission.student_id == current_student.id)
        .order_by(desc(CodingSubmission.created_at))
        .limit(limit)
    ).scalars().all()
    return [
        CodeSubmissionOut(
            id=sub.id,
            language_slug=sub.language.slug if sub.language else "",
            topic_slug=sub.topic.slug if sub.topic else None,
            question_id=sub.question_id,
            status=sub.status,
            passed=sub.passed,
            score_percent=sub.score_percent,
            stdout=sub.stdout,
            stderr=sub.stderr,
            compile_output=sub.compile_output,
            execution_time_ms=sub.execution_time_ms,
            memory_kb=sub.memory_kb,
            error_type=sub.error_type,
            ai_feedback=sub.ai_feedback,
            test_results_json=sub.test_results_json or [],
            created_at=sub.created_at,
        )
        for sub in rows
    ]
