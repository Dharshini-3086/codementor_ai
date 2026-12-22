"""Three-layer Long-Term Agent Memory backed by PostgreSQL + ChromaDB.

Layers:
1. Short-term memory: recent messages & active topic in the current LearningSession.
2. Episodic memory: individual timestamped learning events (strictly per student_id).
3. Semantic memory: evidence-weighted generalized beliefs about mastery, weaknesses,
   strengths, readiness, and preferences (updated with rolling evidence, never
   permanently condemning a student after a single wrong answer).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.ai.rag import chroma_manager
from backend.models import ChatMessage, EpisodicMemory, LearningSession, SemanticMemory


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _upsert_vector(
    vector_id: str,
    text: str,
    student_id: int,
    layer: str,
    language_slug: Optional[str],
    topic_slug: Optional[str],
    category: str,
) -> None:
    try:
        chroma_manager.memory_collection.upsert(
            ids=[vector_id],
            documents=[text],
            metadatas=[
                {
                    "student_id": str(student_id),
                    "layer": layer,
                    "language_slug": (language_slug or "general").lower(),
                    "topic_slug": (topic_slug or "general").lower(),
                    "category": category,
                }
            ],
        )
    except Exception:
        # Vector sync errors must not break structured PostgreSQL persistence
        pass


def _delete_vector(vector_id: Optional[str]) -> None:
    if not vector_id:
        return
    try:
        chroma_manager.memory_collection.delete(ids=[vector_id])
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Layer 1: Short-Term Memory (Current Session Context)
# ---------------------------------------------------------------------------
def get_short_term_memory(db: Session, student_id: int, session_id: Optional[int], limit: int = 10) -> dict[str, Any]:
    """Return active session info and recent conversation turns strictly for student_id."""
    if not session_id:
        return {"session_id": None, "language_slug": None, "topic_slug": None, "recent_messages": []}

    session = db.execute(
        select(LearningSession).where(
            LearningSession.id == session_id,
            LearningSession.student_id == student_id,
        )
    ).scalar_one_or_none()
    if not session:
        return {"session_id": None, "language_slug": None, "topic_slug": None, "recent_messages": []}

    msgs = (
        db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id, ChatMessage.student_id == student_id)
            .order_by(desc(ChatMessage.created_at))
            .limit(limit)
        )
        .scalars()
        .all()
    )
    msgs = list(reversed(msgs))
    return {
        "session_id": session.id,
        "title": session.title,
        "language_slug": session.language.slug if session.language else None,
        "topic_slug": session.topic.slug if session.topic else None,
        "recent_messages": [
            {"role": m.role, "content": m.content, "language_slug": m.language_slug, "topic_slug": m.topic_slug}
            for m in msgs
        ],
    }


# ---------------------------------------------------------------------------
# Layer 2: Episodic Memory (Individual Learning Events)
# ---------------------------------------------------------------------------
def save_learning_event(
    db: Session,
    student_id: int,
    event_type: str,
    summary: str,
    language_slug: Optional[str] = None,
    topic_slug: Optional[str] = None,
    session_id: Optional[int] = None,
    evidence_score: Optional[float] = None,
    importance: float = 0.65,
    metadata: Optional[dict[str, Any]] = None,
    dedup_window_minutes: int = 10,
) -> tuple[EpisodicMemory, bool]:
    """Persist an episodic event with near-duplicate suppression. Returns (record, created_bool)."""
    lang = language_slug.lower().strip() if language_slug else None
    topic = topic_slug.lower().strip() if topic_slug else None
    clean_summary = " ".join(summary.strip().split())

    cutoff = datetime.now(timezone.utc) - timedelta(minutes=dedup_window_minutes)
    existing = db.execute(
        select(EpisodicMemory)
        .where(
            EpisodicMemory.student_id == student_id,
            EpisodicMemory.event_type == event_type,
            EpisodicMemory.language_slug == lang,
            EpisodicMemory.topic_slug == topic,
            EpisodicMemory.summary == clean_summary,
            EpisodicMemory.created_at >= cutoff,
        )
        .limit(1)
    ).scalar_one_or_none()
    if existing:
        return existing, False

    record = EpisodicMemory(
        student_id=student_id,
        session_id=session_id,
        language_slug=lang,
        topic_slug=topic,
        event_type=event_type,
        summary=clean_summary,
        evidence_score=evidence_score,
        importance=max(0.1, min(1.0, float(importance))),
        metadata_json=metadata or {},
    )
    db.add(record)
    db.flush()

    vector_id = f"ep_{student_id}_{record.id}"
    record.vector_id = vector_id
    db.commit()
    db.refresh(record)

    _upsert_vector(
        vector_id=vector_id,
        text=f"[{lang or 'general'}/{topic or 'general'}] ({event_type}) {clean_summary}",
        student_id=student_id,
        layer="episodic",
        language_slug=lang,
        topic_slug=topic,
        category=event_type,
    )
    return record, True


# ---------------------------------------------------------------------------
# Layer 3: Semantic Memory (Evidence-Weighted Student Profile)
# ---------------------------------------------------------------------------
def _compute_status(mastery: float, evidence_count: int, negative_evidence: int, positive_evidence: int) -> tuple[str, str]:
    """Derive (status, category) without falsely labeling a single mistake as permanent weakness."""
    if evidence_count == 1:
        if mastery >= 80:
            return "strong", "strength"
        if mastery < 55:
            # Single low data point -> tentative ("emerging"), NOT permanent weakness!
            return "emerging", "mastery"
        return "emerging", "mastery"

    if mastery >= 80 and positive_evidence >= 1:
        return "strong", "strength"
    if mastery < 55 and negative_evidence >= 2:
        return "weak", "weakness"
    if mastery >= 60 and negative_evidence >= 1 and positive_evidence >= 1:
        return "improving", "mastery"
    if mastery < 60:
        return "emerging", "weakness" if negative_evidence >= 2 else "mastery"
    return "improving", "mastery"


def update_semantic_memory(
    db: Session,
    student_id: int,
    language_slug: str,
    topic_slug: str,
    observed_score: Optional[float] = None,
    signal: Optional[str] = None,  # "struggle" | "success" | "improving" | "preference" | "readiness"
    statement: Optional[str] = None,
    category: Optional[str] = None,
    memory_key: Optional[str] = None,
    reason: str = "New learning evidence recorded",
) -> SemanticMemory:
    """Create or update a student's semantic belief using weighted rolling evidence."""
    lang = (language_slug or "general").lower().strip()
    topic = (topic_slug or "general").lower().strip()
    key = memory_key or (f"pref:{topic}" if signal == "preference" else f"{lang}:{topic}:mastery")

    record = db.execute(
        select(SemanticMemory).where(
            SemanticMemory.student_id == student_id,
            SemanticMemory.memory_key == key,
        )
    ).scalar_one_or_none()

    # Map qualitative signals when numeric score isn't provided
    if observed_score is None:
        if signal == "struggle":
            observed_score = 35.0
        elif signal == "success":
            observed_score = 88.0
        elif signal == "improving":
            observed_score = 72.0
        elif signal == "readiness":
            observed_score = 85.0
        elif signal == "preference":
            observed_score = 100.0

    is_preference = signal == "preference" or category == "preference"

    if record is None:
        if is_preference:
            status = "preference"
            cat = "preference"
            mastery = 100.0
            conf = 0.75
            pos, neg = 1, 0
            stmt = statement or f"Student prefers {topic.replace('_', ' ')} explanations."
        else:
            score = float(observed_score if observed_score is not None else 50.0)
            pos = 1 if score >= 70 else 0
            neg = 1 if score < 55 else 0
            mastery = round(score, 1)
            conf = 0.40 if signal == "struggle" else 0.38
            status, cat = _compute_status(mastery, 1, neg, pos)
            if signal == "readiness" and mastery >= 80:
                status, cat = "ready", "readiness"
            stmt = statement or _format_statement(lang, topic, status, mastery, 1)

        record = SemanticMemory(
            student_id=student_id,
            memory_key=key,
            category=category or cat,
            language_slug=lang if not is_preference else None,
            topic_slug=topic if not is_preference else None,
            statement=stmt,
            mastery_score=mastery,
            confidence=round(conf, 2),
            evidence_count=1,
            positive_evidence=pos,
            negative_evidence=neg,
            status=status,
            history_json=[{"at": _utcnow_iso(), "mastery": mastery, "status": status, "reason": reason}],
        )
        db.add(record)
        db.flush()
        record.vector_id = f"sem_{student_id}_{record.id}"
    else:
        if is_preference:
            record.statement = statement or record.statement
            record.evidence_count += 1
            record.confidence = round(min(0.98, record.confidence + 0.08), 2)
            record.status = "preference"
            record.category = "preference"
        else:
            prev_mastery = record.mastery_score
            prev_status = record.status
            score = float(observed_score if observed_score is not None else prev_mastery)
            # Recency-weighted EMA (0.6 new evidence, 0.4 prior) so real improvement updates status clearly
            new_mastery = round((0.4 * prev_mastery) + (0.6 * score), 1)
            record.mastery_score = max(0.0, min(100.0, new_mastery))
            record.evidence_count += 1
            if score >= 70:
                record.positive_evidence += 1
            elif score < 55:
                record.negative_evidence += 1
            record.confidence = round(min(0.97, 0.35 + (0.15 * record.evidence_count)), 2)
            new_status, new_cat = _compute_status(
                record.mastery_score, record.evidence_count, record.negative_evidence, record.positive_evidence
            )
            # If the learner achieved >= 85% after previously struggling, explicitly recognize improvement
            if prev_status in ("weak", "emerging") and score >= 85:
                new_status = "strong" if record.mastery_score >= 80 else "improving"
                new_cat = "strength" if new_status == "strong" else "mastery"
            record.status = new_status
            record.category = category or new_cat
            record.statement = statement or _format_statement(
                lang, topic, record.status, record.mastery_score, record.evidence_count
            )

        hist = list(record.history_json or [])
        hist.append(
            {
                "at": _utcnow_iso(),
                "observed_score": observed_score,
                "mastery": record.mastery_score,
                "status": record.status,
                "reason": reason,
            }
        )
        record.history_json = hist[-20:]

    db.commit()
    db.refresh(record)

    _upsert_vector(
        vector_id=record.vector_id or f"sem_{student_id}_{record.id}",
        text=f"[{record.language_slug or 'general'}/{record.topic_slug or 'general'}] ({record.status}) {record.statement}",
        student_id=student_id,
        layer="semantic",
        language_slug=record.language_slug,
        topic_slug=record.topic_slug,
        category=record.category,
    )
    return record


def _format_statement(lang: str, topic: str, status: str, mastery: float, evidence_count: int) -> str:
    pretty_lang = {"python": "Python", "java": "Java", "c": "C", "cpp": "C++", "javascript": "JavaScript"}.get(
        lang, lang.title()
    )
    pretty_topic = topic.replace("-", " ").title()
    if status == "strong":
        return f"Student demonstrates strong understanding of {pretty_lang} {pretty_topic} (mastery {mastery:.0f}% across {evidence_count} check-ins)."
    if status == "weak":
        return f"Student struggles with {pretty_lang} {pretty_topic} and needs guided practice (mastery {mastery:.0f}% across {evidence_count} check-ins)."
    if status == "improving":
        return f"Student is improving in {pretty_lang} {pretty_topic} (mastery {mastery:.0f}% across {evidence_count} check-ins)."
    if status == "ready":
        return f"Student is ready for intermediate {pretty_lang} {pretty_topic} exercises (mastery {mastery:.0f}%)."
    return f"Early evidence for {pretty_lang} {pretty_topic} (mastery {mastery:.0f}%, {evidence_count} observation — gathering more evidence)."


# ---------------------------------------------------------------------------
# Retrieval (Strictly Filtered by Student ID and Language!)
# ---------------------------------------------------------------------------
def retrieve_relevant_memories(
    db: Session,
    student_id: int,
    query: str,
    language_slug: Optional[str] = None,
    topic_slug: Optional[str] = None,
    limit: int = 6,
) -> dict[str, list[dict[str, Any]]]:
    """Retrieve episodic & semantic memories strictly isolated to student_id and language_slug."""
    lang = language_slug.lower().strip() if language_slug else None

    # Structured SQL retrieval guarantees strict isolation even before vector search
    sem_q = select(SemanticMemory).where(SemanticMemory.student_id == student_id)
    ep_q = select(EpisodicMemory).where(EpisodicMemory.student_id == student_id)
    if lang:
        sem_q = sem_q.where((SemanticMemory.language_slug == lang) | (SemanticMemory.language_slug.is_(None)))
        ep_q = ep_q.where(EpisodicMemory.language_slug == lang)

    sem_rows = db.execute(sem_q.order_by(desc(SemanticMemory.updated_at)).limit(limit)).scalars().all()
    ep_rows = db.execute(ep_q.order_by(desc(EpisodicMemory.created_at)).limit(limit)).scalars().all()

    # Semantic vector similarity boost within the same student_id (+ optional language)
    vector_hits: list[dict[str, Any]] = []
    try:
        col = chroma_manager.memory_collection
        if col.count() > 0:
            clauses: list[dict[str, Any]] = [{"student_id": {"$eq": str(student_id)}}]
            if lang:
                clauses.append({"language_slug": {"$in": [lang, "general"]}})
            where_filter: dict[str, Any] = {"$and": clauses} if len(clauses) > 1 else clauses[0]
            res = col.query(query_texts=[query], n_results=min(limit, col.count()), where=where_filter)
            for doc, meta, dist in zip(
                (res.get("documents") or [[]])[0],
                (res.get("metadatas") or [[]])[0],
                (res.get("distances") or [[]])[0],
            ):
                vector_hits.append(
                    {
                        "layer": meta.get("layer"),
                        "language_slug": meta.get("language_slug"),
                        "topic_slug": meta.get("topic_slug"),
                        "category": meta.get("category"),
                        "similarity": round(max(0.0, 1.0 - float(dist)), 3),
                        "text": doc,
                    }
                )
    except Exception:
        pass

    return {
        "semantic": [
            {
                "id": r.id,
                "memory_key": r.memory_key,
                "category": r.category,
                "language_slug": r.language_slug,
                "topic_slug": r.topic_slug,
                "statement": r.statement,
                "mastery_score": r.mastery_score,
                "confidence": r.confidence,
                "evidence_count": r.evidence_count,
                "status": r.status,
            }
            for r in sem_rows
        ],
        "episodic": [
            {
                "id": r.id,
                "language_slug": r.language_slug,
                "topic_slug": r.topic_slug,
                "event_type": r.event_type,
                "summary": r.summary,
                "evidence_score": r.evidence_score,
                "created_at": r.created_at.isoformat(),
            }
            for r in ep_rows
        ],
        "vector_matches": vector_hits,
    }


def get_weak_and_strong_topics(
    db: Session, student_id: int, language_slug: Optional[str] = None
) -> dict[str, list[dict[str, Any]]]:
    q = select(SemanticMemory).where(
        SemanticMemory.student_id == student_id,
        SemanticMemory.category != "preference",
    )
    if language_slug:
        q = q.where(SemanticMemory.language_slug == language_slug.lower().strip())
    rows = db.execute(q.order_by(SemanticMemory.mastery_score)).scalars().all()
    weak, improving, strong = [], [], []
    for r in rows:
        item = {
            "language_slug": r.language_slug,
            "topic_slug": r.topic_slug,
            "statement": r.statement,
            "mastery_score": r.mastery_score,
            "confidence": r.confidence,
            "evidence_count": r.evidence_count,
            "status": r.status,
        }
        if r.status == "weak" or (r.mastery_score < 55 and r.evidence_count >= 1):
            weak.append(item)
        elif r.status == "strong" or r.mastery_score >= 80:
            strong.append(item)
        else:
            improving.append(item)
    return {"weak": weak, "improving": improving, "strong": strong}


def delete_episodic_memory(db: Session, student_id: int, memory_id: int) -> bool:
    rec = db.execute(
        select(EpisodicMemory).where(EpisodicMemory.id == memory_id, EpisodicMemory.student_id == student_id)
    ).scalar_one_or_none()
    if not rec:
        return False
    _delete_vector(rec.vector_id)
    db.delete(rec)
    db.commit()
    return True


def delete_semantic_memory(db: Session, student_id: int, memory_id: int) -> bool:
    rec = db.execute(
        select(SemanticMemory).where(SemanticMemory.id == memory_id, SemanticMemory.student_id == student_id)
    ).scalar_one_or_none()
    if not rec:
        return False
    _delete_vector(rec.vector_id)
    db.delete(rec)
    db.commit()
    return True
