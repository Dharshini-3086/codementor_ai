"""Personalized dashboard, progress breakdown, and recommendation endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.auth import get_current_student
from backend.database import get_db
from backend.models import Student
from backend.services.analytics_service import (
    build_dashboard_summary,
    build_progress_breakdown,
    refresh_recommendations,
)

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard & Recommendations"])


@router.get("/summary")
def dashboard_summary(
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return build_dashboard_summary(db, current_student.id, preferred_language=current_student.preferred_language)


@router.get("/progress")
def learning_progress(
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return build_progress_breakdown(db, current_student.id)


@router.post("/recommendations/refresh")
def regenerate_recommendations(
    focus_language: Optional[str] = Query(None),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    recs = refresh_recommendations(db, current_student.id, focus_language=focus_language or current_student.preferred_language)
    return [
        {
            "id": r.id,
            "language_slug": r.language_slug,
            "topic_slug": r.topic_slug,
            "rec_type": r.rec_type,
            "difficulty": r.difficulty,
            "title": r.title,
            "reason": r.reason,
            "priority": r.priority,
        }
        for r in recs
    ]
