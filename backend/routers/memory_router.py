"""Long-term memory inspection & deletion endpoints (strictly per student)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.ai.memory import (
    delete_episodic_memory,
    delete_semantic_memory,
    get_weak_and_strong_topics,
)
from backend.auth import get_current_student
from backend.database import get_db
from backend.models import EpisodicMemory, SemanticMemory, Student
from backend.schemas import EpisodicMemoryOut, SemanticMemoryOut

router = APIRouter(prefix="/api/memory", tags=["Long-Term Memory"])


@router.get("/overview")
def memory_overview(
    language_slug: Optional[str] = Query(None),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    lang = language_slug.lower().strip() if language_slug else None
    ep_q = select(EpisodicMemory).where(EpisodicMemory.student_id == current_student.id)
    sem_q = select(SemanticMemory).where(SemanticMemory.student_id == current_student.id)
    if lang:
        ep_q = ep_q.where(EpisodicMemory.language_slug == lang)
        sem_q = sem_q.where((SemanticMemory.language_slug == lang) | (SemanticMemory.language_slug.is_(None)))

    episodic = db.execute(ep_q.order_by(desc(EpisodicMemory.created_at)).limit(100)).scalars().all()
    semantic = db.execute(sem_q.order_by(desc(SemanticMemory.updated_at)).limit(100)).scalars().all()
    grouped = get_weak_and_strong_topics(db, current_student.id, language_slug=lang)
    preferences = [SemanticMemoryOut.model_validate(s) for s in semantic if s.category == "preference"]

    return {
        "student_id": current_student.id,
        "language_filter": lang,
        "strong_topics": grouped["strong"],
        "improving_topics": grouped["improving"],
        "weak_topics": grouped["weak"],
        "preferences": [p.model_dump() for p in preferences],
        "semantic_memories": [SemanticMemoryOut.model_validate(s).model_dump() for s in semantic],
        "episodic_memories": [EpisodicMemoryOut.model_validate(e).model_dump() for e in episodic],
    }


@router.delete("/episodic/{memory_id}")
def remove_episodic(
    memory_id: int,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    deleted = delete_episodic_memory(db, current_student.id, memory_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episodic memory not found.")
    return {"deleted": True, "id": memory_id}


@router.delete("/semantic/{memory_id}")
def remove_semantic(
    memory_id: int,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    deleted = delete_semantic_memory(db, current_student.id, memory_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Semantic memory not found.")
    return {"deleted": True, "id": memory_id}
