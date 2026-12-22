"""Adaptive quiz generation, submission, and attempt history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.auth import get_current_student
from backend.database import get_db
from backend.models import QuizAttempt, Student
from backend.schemas import QuizGenerateRequest, QuizSubmitRequest
from backend.services.quiz_service import evaluate_quiz_submission, generate_adaptive_quiz

router = APIRouter(prefix="/api/quiz", tags=["Adaptive Quizzes"])


@router.post("/generate")
def generate_quiz(
    payload: QuizGenerateRequest,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    try:
        return generate_adaptive_quiz(
            db=db,
            student_id=current_student.id,
            language_slug=payload.language_slug,
            topic_slug=payload.topic_slug,
            difficulty=payload.difficulty,
            num_questions=payload.num_questions,
            question_types=payload.question_types,
            student_level=current_student.skill_level,
            use_ai_generation=payload.use_ai_generation,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/submit")
def submit_quiz(
    payload: QuizSubmitRequest,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    try:
        return evaluate_quiz_submission(
            db=db,
            student_id=current_student.id,
            language_slug=payload.language_slug,
            topic_slug=payload.topic_slug,
            difficulty=payload.difficulty,
            answers=[a.model_dump() for a in payload.answers],
            duration_seconds=payload.duration_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/attempts")
def list_quiz_attempts(
    limit: int = Query(20, ge=1, le=100),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(QuizAttempt)
        .where(QuizAttempt.student_id == current_student.id)
        .order_by(desc(QuizAttempt.created_at))
        .limit(limit)
    ).scalars().all()
    return [
        {
            "id": q.id,
            "language_slug": q.language.slug if q.language else "",
            "language_name": q.language.name if q.language else "",
            "topic_slug": q.topic.slug if q.topic else "",
            "topic_title": q.topic.title if q.topic else "",
            "difficulty": q.difficulty,
            "total_questions": q.total_questions,
            "correct_answers": q.correct_answers,
            "score_percent": q.score_percent,
            "feedback": q.feedback,
            "created_at": q.created_at.isoformat(),
        }
        for q in rows
    ]
