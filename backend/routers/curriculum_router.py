"""Programming languages & structured topic curriculum endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.auth import get_current_student
from backend.database import get_db
from backend.models import ProgrammingLanguage, ProgrammingTopic, SemanticMemory, Student
from backend.schemas import LanguageOut, TopicOut

router = APIRouter(prefix="/api/languages", tags=["Curriculum"])


@router.get("", response_model=list[LanguageOut])
def list_languages(db: Session = Depends(get_db)):
    langs = db.execute(select(ProgrammingLanguage).order_by(ProgrammingLanguage.display_order)).scalars().all()
    out = []
    for l in langs:
        item = LanguageOut.model_validate(l)
        item.topic_count = len(l.topics)
        out.append(item)
    return out


@router.get("/{language_slug}/topics", response_model=list[TopicOut])
def list_topics(
    language_slug: str,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    lang = db.execute(
        select(ProgrammingLanguage).where(ProgrammingLanguage.slug == language_slug.lower().strip())
    ).scalar_one_or_none()
    if not lang:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Language '{language_slug}' not found.")

    topics = db.execute(
        select(ProgrammingTopic).where(ProgrammingTopic.language_id == lang.id).order_by(ProgrammingTopic.order_index)
    ).scalars().all()

    mems = db.execute(
        select(SemanticMemory).where(
            SemanticMemory.student_id == current_student.id,
            SemanticMemory.language_slug == lang.slug,
            SemanticMemory.category != "preference",
        )
    ).scalars().all()
    mem_map = {m.topic_slug: m for m in mems if m.topic_slug}

    result = []
    for t in topics:
        item = TopicOut.model_validate(t)
        if t.slug in mem_map:
            item.mastery_score = mem_map[t.slug].mastery_score
            item.status = mem_map[t.slug].status
        result.append(item)
    return result
