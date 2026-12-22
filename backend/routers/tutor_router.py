"""AI Tutor chat & persistent learning session endpoints."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.ai.agent import run_tutor_agent
from backend.auth import get_current_student
from backend.database import get_db
from backend.models import ChatMessage, LearningSession, ProgrammingLanguage, ProgrammingTopic, Student
from backend.schemas import ChatMessageOut, SessionOut, TutorChatRequest, TutorChatResponse

logger = logging.getLogger("codementor.tutor_router")
router = APIRouter(prefix="/api/tutor", tags=["AI Tutor"])


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(current_student: Student = Depends(get_current_student), db: Session = Depends(get_db)):
    sessions = db.execute(
        select(LearningSession)
        .where(LearningSession.student_id == current_student.id)
        .order_by(desc(LearningSession.last_activity_at))
        .limit(30)
    ).scalars().all()

    if not sessions:
        return []

    session_ids = [s.id for s in sessions]
    counts_rows = db.execute(
        select(ChatMessage.session_id, func.count(ChatMessage.id))
        .where(ChatMessage.session_id.in_(session_ids))
        .group_by(ChatMessage.session_id)
    ).all()
    counts_map = {sid: cnt for sid, cnt in counts_rows}

    return [
        SessionOut(
            id=s.id,
            title=s.title,
            summary=s.summary,
            language_slug=s.language.slug if s.language else None,
            topic_slug=s.topic.slug if s.topic else None,
            started_at=s.started_at,
            last_activity_at=s.last_activity_at,
            message_count=counts_map.get(s.id, 0),
        )
        for s in sessions
    ]


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageOut])
def get_session_messages(
    session_id: int,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    sess = db.execute(
        select(LearningSession).where(
            LearningSession.id == session_id,
            LearningSession.student_id == current_student.id,
        )
    ).scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning session not found.")

    msgs = db.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == sess.id, ChatMessage.student_id == current_student.id)
        .order_by(ChatMessage.created_at)
    ).scalars().all()
    return [ChatMessageOut.model_validate(m) for m in msgs]


@router.post("/chat", response_model=TutorChatResponse)
def tutor_chat(
    payload: TutorChatRequest,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    t_req = time.perf_counter()
    lang_slug = payload.language_slug.lower().strip()
    lang = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.slug == lang_slug)).scalar_one_or_none()
    if not lang:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported language '{lang_slug}'.")

    topic = None
    if payload.topic_slug:
        topic = db.execute(
            select(ProgrammingTopic).where(
                ProgrammingTopic.language_id == lang.id,
                ProgrammingTopic.slug == payload.topic_slug.lower().strip(),
            )
        ).scalar_one_or_none()

    session = None
    is_new_session = False
    if payload.session_id is not None:
        session = db.execute(
            select(LearningSession).where(
                LearningSession.id == payload.session_id,
                LearningSession.student_id == current_student.id,
            )
        ).scalar_one_or_none()
        if not session:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found for this student.")

    if session is None:
        is_new_session = True
        short_title = payload.message.strip()[:60]
        session = LearningSession(
            student_id=current_student.id,
            language_id=lang.id,
            topic_id=topic.id if topic else None,
            title=f"{lang.name}: {short_title}" if len(short_title) < 55 else f"{lang.name}: {short_title}...",
        )
        db.add(session)
        db.flush()
        db.commit()
        db.refresh(session)

    # IMPORTANT: Do NOT commit user_msg before run_tutor_agent()!
    # Committing user_msg early caused two bugs:
    # 1. Partial/orphaned user messages (and duplicate retries) if an error occurred.
    # 2. The current user message appeared in short_term memory AND was appended again to the LLM prompt.
    try:
        agent_state = run_tutor_agent(
            db=db,
            student=current_student,
            message=payload.message,
            language_slug=lang.slug,
            topic_slug=topic.slug if topic else None,
            session_id=session.id,
        )
    except Exception:
        db.rollback()
        if is_new_session:
            try:
                db.delete(session)
                db.commit()
            except Exception:
                db.rollback()
        logger.exception("Unhandled error in /api/tutor/chat session=%s", session.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Tutor agent failed while processing your message. Please try again.",
        )

    # Persist user + assistant messages atomically in a single transaction
    t_db = time.perf_counter()
    now_ts = datetime.now(timezone.utc)
    user_msg = ChatMessage(
        session_id=session.id,
        student_id=current_student.id,
        role="user",
        content=payload.message,
        language_slug=lang.slug,
        topic_slug=topic.slug if topic else None,
        created_at=now_ts,
    )
    assistant_msg = ChatMessage(
        session_id=session.id,
        student_id=current_student.id,
        role="assistant",
        content=agent_state["reply"],
        language_slug=agent_state["language_slug"],
        topic_slug=agent_state.get("topic_slug"),
        metadata_json={
            "intent": agent_state.get("intent"),
            "tools_used": agent_state.get("tools_used", []),
            "saved_events": agent_state.get("saved_events", []),
            "memory_updates": agent_state.get("memory_updates", []),
            "llm_configured": agent_state.get("llm_configured", False),
            "llm_model_used": agent_state.get("llm_model_used"),
            "llm_error_category": agent_state.get("llm_error_category"),
            "used_fallback": agent_state.get("used_fallback", False),
        },
        created_at=datetime.now(timezone.utc),
    )
    try:
        db.add(user_msg)
        db.add(assistant_msg)
        session.last_activity_at = datetime.now(timezone.utc)
        session.summary = (
            f"Last intent: {agent_state.get('intent')} "
            f"({agent_state.get('language_slug')}/{agent_state.get('topic_slug') or 'general'})"
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed saving chat turn session=%s", session.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error while saving the conversation turn.",
        )

    logger.info(
        "POST /api/tutor/chat session=%d total_ms=%.1f db_save_ms=%.1f model=%s fallback=%s",
        session.id,
        (time.perf_counter() - t_req) * 1000.0,
        (time.perf_counter() - t_db) * 1000.0,
        agent_state.get("llm_model_used"),
        agent_state.get("used_fallback"),
    )

    memories_flat = []
    mem_obj = agent_state.get("memories") or {}
    for m in (mem_obj.get("semantic") or [])[:4]:
        memories_flat.append({"layer": "semantic", **m})
    for e in (mem_obj.get("episodic") or [])[:4]:
        memories_flat.append({"layer": "episodic", **e})

    return TutorChatResponse(
        session_id=session.id,
        reply=agent_state["reply"],
        language_slug=agent_state["language_slug"],
        topic_slug=agent_state.get("topic_slug"),
        intent=agent_state.get("intent", "explanation"),
        llm_configured=agent_state.get("llm_configured", False),
        llm_model_used=agent_state.get("llm_model_used"),
        llm_error_category=agent_state.get("llm_error_category"),
        used_fallback=agent_state.get("used_fallback", False),
        tools_used=agent_state.get("tools_used", []),
        retrieved_memories=memories_flat,
        retrieved_resources=agent_state.get("rag_resources", []),
        saved_events=agent_state.get("saved_events", []),
        memory_updates=agent_state.get("memory_updates", []),
        recommended_next=agent_state.get("recommended_next"),
        suggested_followups=agent_state.get("suggested_followups", []),
    )
