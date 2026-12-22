"""Analytics, learning progress tracking, and memory-driven AI recommendation engine."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.models import (
    CodingSubmission,
    EpisodicMemory,
    LearningSession,
    ProgrammingLanguage,
    ProgrammingTopic,
    QuizAttempt,
    Recommendation,
    SemanticMemory,
)


def recommend_next_topic_data(
    db: Session, student_id: int, language_slug: Optional[str] = None
) -> dict[str, Any]:
    """Recommend next topic, revision topic, difficulty, and practice action from student memory."""
    lang_slug = (language_slug or "python").lower().strip()
    lang = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.slug == lang_slug)).scalar_one_or_none()
    if not lang:
        lang = db.execute(select(ProgrammingLanguage).order_by(ProgrammingLanguage.display_order)).scalar_one_or_none()
    if not lang:
        return {"language_slug": lang_slug, "topic_slug": None, "title": "Start Learning", "reason": "No languages seeded.", "difficulty": "beginner", "rec_type": "next_topic"}

    topics = db.execute(
        select(ProgrammingTopic)
        .where(ProgrammingTopic.language_id == lang.id)
        .order_by(ProgrammingTopic.order_index)
    ).scalars().all()

    sem_rows = db.execute(
        select(SemanticMemory).where(
            SemanticMemory.student_id == student_id,
            SemanticMemory.language_slug == lang.slug,
            SemanticMemory.category != "preference",
        )
    ).scalars().all()
    mastery_by_topic = {r.topic_slug: r for r in sem_rows if r.topic_slug}

    # Priority 1: Weak topic with multiple negative signals -> Revision!
    weak_candidates = [
        t for t in topics if (t.slug in mastery_by_topic and mastery_by_topic[t.slug].status == "weak")
    ]
    if weak_candidates:
        t = sorted(weak_candidates, key=lambda x: mastery_by_topic[x.slug].mastery_score)[0]
        mem = mastery_by_topic[t.slug]
        return {
            "language_slug": lang.slug,
            "topic_slug": t.slug,
            "topic_title": t.title,
            "rec_type": "revision",
            "difficulty": "beginner",
            "title": f"Revise {lang.name}: {t.title}",
            "reason": (
                f"Your recorded mastery in {lang.name} {t.title} is {mem.mastery_score:.0f}% "
                f"across {mem.evidence_count} check-ins. Short guided practice with hints will lock it in."
            ),
            "priority": 1,
        }

    # Priority 2: Emerging or improving topic -> Targeted practice
    improving_candidates = [
        t
        for t in topics
        if t.slug in mastery_by_topic and mastery_by_topic[t.slug].status in ("emerging", "improving")
    ]
    if improving_candidates:
        t = sorted(improving_candidates, key=lambda x: mastery_by_topic[x.slug].mastery_score)[0]
        mem = mastery_by_topic[t.slug]
        diff = "intermediate" if mem.mastery_score >= 68 else "beginner"
        return {
            "language_slug": lang.slug,
            "topic_slug": t.slug,
            "topic_title": t.title,
            "rec_type": "practice",
            "difficulty": diff,
            "title": f"Strengthen {lang.name}: {t.title}",
            "reason": (
                f"You are at {mem.mastery_score:.0f}% mastery in {lang.name} {t.title} "
                f"({mem.status}). One more quiz or coding challenge will solidify this topic."
            ),
            "priority": 2,
        }

    # Priority 3: First not-started topic whose prerequisites are strong (or in order)
    strong_slugs = {slug for slug, mem in mastery_by_topic.items() if mem.mastery_score >= 75}
    for t in topics:
        if t.slug not in mastery_by_topic:
            prereqs_met = all(p in strong_slugs for p in (t.prerequisites or []))
            return {
                "language_slug": lang.slug,
                "topic_slug": t.slug,
                "topic_title": t.title,
                "rec_type": "next_topic",
                "difficulty": t.difficulty if prereqs_met or not t.prerequisites else "beginner",
                "title": f"Next up: {lang.name} {t.title}",
                "reason": (
                    f"Ready to explore {t.title}: {t.description}"
                    if prereqs_met or not t.prerequisites
                    else f"Next structured lesson in your {lang.name} learning path (recommended prerequisite: {', '.join(t.prerequisites)})."
                ),
                "priority": 2,
            }

    # All topics mastered -> challenge mode!
    last_topic = topics[-1]
    return {
        "language_slug": lang.slug,
        "topic_slug": last_topic.slug,
        "topic_title": last_topic.title,
        "rec_type": "difficulty",
        "difficulty": "advanced",
        "title": f"Level up with Advanced {lang.name} Challenges",
        "reason": f"You have practiced all {len(topics)} topics in {lang.name}. Tackle advanced DSA problems next!",
        "priority": 3,
    }


def refresh_recommendations(db: Session, student_id: int, focus_language: Optional[str] = None) -> list[Recommendation]:
    """Regenerate personalized recommendations across active languages using current memories."""
    db.execute(
        select(Recommendation).where(Recommendation.student_id == student_id, Recommendation.is_dismissed == False)  # noqa: E712
    )
    old = db.execute(
        select(Recommendation).where(Recommendation.student_id == student_id, Recommendation.is_dismissed == False)  # noqa: E712
    ).scalars().all()
    for o in old:
        db.delete(o)
    db.flush()

    langs = db.execute(select(ProgrammingLanguage).order_by(ProgrammingLanguage.display_order)).scalars().all()
    ordered = sorted(langs, key=lambda l: (0 if l.slug == focus_language else 1, l.display_order))

    created: list[Recommendation] = []
    for idx, lang in enumerate(ordered[:3]):
        rec_data = recommend_next_topic_data(db, student_id, lang.slug)
        rec = Recommendation(
            student_id=student_id,
            language_slug=rec_data["language_slug"],
            topic_slug=rec_data.get("topic_slug"),
            rec_type=rec_data["rec_type"],
            difficulty=rec_data["difficulty"],
            title=rec_data["title"],
            reason=rec_data["reason"],
            priority=idx + 1,
        )
        db.add(rec)
        created.append(rec)

    db.commit()
    for r in created:
        db.refresh(r)
    return created


def build_dashboard_summary(db: Session, student_id: int, preferred_language: str = "python") -> dict[str, Any]:
    total_sessions = db.execute(
        select(func.count(LearningSession.id)).where(LearningSession.student_id == student_id)
    ).scalar_one()

    quiz_attempts = db.execute(
        select(QuizAttempt).where(QuizAttempt.student_id == student_id).order_by(desc(QuizAttempt.created_at))
    ).scalars().all()
    submissions = db.execute(
        select(CodingSubmission).where(CodingSubmission.student_id == student_id).order_by(desc(CodingSubmission.created_at))
    ).scalars().all()
    sem_memories = db.execute(
        select(SemanticMemory).where(SemanticMemory.student_id == student_id, SemanticMemory.category != "preference")
    ).scalars().all()
    recent_events = db.execute(
        select(EpisodicMemory)
        .where(EpisodicMemory.student_id == student_id)
        .order_by(desc(EpisodicMemory.created_at))
        .limit(10)
    ).scalars().all()

    studied_langs = sorted(
        {m.language_slug for m in sem_memories if m.language_slug}
        | {e.language_slug for e in recent_events if e.language_slug}
        | {qa.language.slug for qa in quiz_attempts if qa.language}
        | {s.language.slug for s in submissions if s.language}
    )

    completed_topics = [m for m in sem_memories if m.status == "strong" or m.mastery_score >= 80]
    weak_topics = [m for m in sem_memories if m.status == "weak" or (m.mastery_score < 55 and m.negative_evidence >= 1)]
    challenges_passed = sum(1 for s in submissions if s.passed and s.question_id is not None)
    avg_quiz = round(sum(q.score_percent for q in quiz_attempts) / len(quiz_attempts), 1) if quiz_attempts else 0.0

    # Ensure fresh recommendations exist
    recs = db.execute(
        select(Recommendation)
        .where(Recommendation.student_id == student_id, Recommendation.is_dismissed == False)  # noqa: E712
        .order_by(Recommendation.priority)
    ).scalars().all()
    if not recs:
        recs = refresh_recommendations(db, student_id, focus_language=preferred_language)

    return {
        "total_sessions": total_sessions,
        "languages_studied": studied_langs,
        "languages_studied_count": len(studied_langs),
        "topics_completed_count": len(completed_topics),
        "topics_needing_improvement_count": len(weak_topics),
        "average_quiz_score": avg_quiz,
        "total_quizzes": len(quiz_attempts),
        "coding_challenges_completed": challenges_passed,
        "total_submissions": len(submissions),
        "topics_completed": [
            {"language_slug": m.language_slug, "topic_slug": m.topic_slug, "mastery_score": m.mastery_score, "status": m.status}
            for m in completed_topics
        ],
        "topics_needing_improvement": [
            {"language_slug": m.language_slug, "topic_slug": m.topic_slug, "mastery_score": m.mastery_score, "status": m.status}
            for m in weak_topics
        ],
        "recent_quiz_scores": [
            {
                "id": q.id,
                "language_slug": q.language.slug if q.language else "",
                "topic_slug": q.topic.slug if q.topic else "",
                "topic_title": q.topic.title if q.topic else "",
                "score_percent": q.score_percent,
                "difficulty": q.difficulty,
                "created_at": q.created_at.isoformat(),
            }
            for q in quiz_attempts[:15]
        ],
        "recent_activity": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "language_slug": e.language_slug,
                "topic_slug": e.topic_slug,
                "summary": e.summary,
                "evidence_score": e.evidence_score,
                "created_at": e.created_at.isoformat(),
            }
            for e in recent_events
        ],
        "recommendations": [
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
        ],
    }


def build_progress_breakdown(db: Session, student_id: int) -> dict[str, Any]:
    langs = db.execute(select(ProgrammingLanguage).order_by(ProgrammingLanguage.display_order)).scalars().all()
    sem_rows = db.execute(
        select(SemanticMemory).where(SemanticMemory.student_id == student_id, SemanticMemory.category != "preference")
    ).scalars().all()
    sem_map = {(r.language_slug, r.topic_slug): r for r in sem_rows}

    lang_breakdown = []
    for lang in langs:
        topics = db.execute(
            select(ProgrammingTopic).where(ProgrammingTopic.language_id == lang.id).order_by(ProgrammingTopic.order_index)
        ).scalars().all()
        topic_items = []
        mastered = 0
        practiced = 0
        scores = []
        for t in topics:
            mem = sem_map.get((lang.slug, t.slug))
            if mem:
                practiced += 1
                scores.append(mem.mastery_score)
                if mem.status == "strong" or mem.mastery_score >= 80:
                    mastered += 1
            topic_items.append(
                {
                    "topic_slug": t.slug,
                    "title": t.title,
                    "difficulty": t.difficulty,
                    "order_index": t.order_index,
                    "mastery_score": mem.mastery_score if mem else 0.0,
                    "status": mem.status if mem else "not_started",
                    "evidence_count": mem.evidence_count if mem else 0,
                }
            )
        lang_breakdown.append(
            {
                "language_slug": lang.slug,
                "language_name": lang.name,
                "total_topics": len(topics),
                "practiced_topics": practiced,
                "mastered_topics": mastered,
                "completion_percent": round((mastered / len(topics)) * 100.0, 1) if topics else 0.0,
                "avg_mastery": round(sum(scores) / len(scores), 1) if scores else 0.0,
                "topics": topic_items,
            }
        )
    return {"languages": lang_breakdown}
