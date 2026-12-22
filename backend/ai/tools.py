"""All 10 LangChain tools bound to an authenticated student's context.

Tools:
1. get_student_memory()
2. get_learning_history()
3. get_weak_topics()
4. retrieve_learning_material()
5. generate_quiz()
6. execute_code()
7. evaluate_submission()
8. save_learning_event()
9. update_semantic_memory()
10. recommend_next_topic()
"""

from __future__ import annotations

import json
from typing import Optional

from langchain_core.tools import tool
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.ai.code_runner import execute_code_sandboxed
from backend.ai.memory import (
    get_weak_and_strong_topics,
    retrieve_relevant_memories,
    save_learning_event as _save_event,
    update_semantic_memory as _update_sem,
)
from backend.ai.rag import retrieve_learning_material as _retrieve_kb
from backend.models import CodingSubmission, EpisodicMemory, QuizAttempt
from backend.services.analytics_service import recommend_next_topic_data
from backend.services.quiz_service import generate_adaptive_quiz
from backend.services.submission_service import evaluate_and_save_submission


def build_tutor_tools(
    db: Session,
    student_id: int,
    student_level: str = "beginner",
    session_id: Optional[int] = None,
    include_code_execution: bool = False,
) -> list:
    """Create the LangChain tool callables strictly scoped to student_id.

    Code execution tools are preserved for compatibility but omitted from the active
    tutor agent by default when code execution is intentionally skipped/unconfigured.
    """

    @tool
    def get_student_memory(query: str, language_slug: Optional[str] = None, topic_slug: Optional[str] = None) -> str:
        """Retrieve relevant episodic and semantic memories for the current student."""
        data = retrieve_relevant_memories(db, student_id, query, language_slug=language_slug, topic_slug=topic_slug, limit=6)
        return json.dumps(data, ensure_ascii=False)

    @tool
    def get_learning_history(language_slug: Optional[str] = None, limit: int = 8) -> str:
        """Get recent quiz attempts, coding submissions, and episodic learning events for the student."""
        ep_q = select(EpisodicMemory).where(EpisodicMemory.student_id == student_id)
        if language_slug:
            ep_q = ep_q.where(EpisodicMemory.language_slug == language_slug.lower().strip())
        events = db.execute(ep_q.order_by(desc(EpisodicMemory.created_at)).limit(limit)).scalars().all()

        quizzes = db.execute(
            select(QuizAttempt).where(QuizAttempt.student_id == student_id).order_by(desc(QuizAttempt.created_at)).limit(limit)
        ).scalars().all()
        subs = db.execute(
            select(CodingSubmission)
            .where(CodingSubmission.student_id == student_id)
            .order_by(desc(CodingSubmission.created_at))
            .limit(limit)
        ).scalars().all()

        return json.dumps(
            {
                "events": [
                    {"language": e.language_slug, "topic": e.topic_slug, "type": e.event_type, "summary": e.summary, "score": e.evidence_score}
                    for e in events
                ],
                "quizzes": [
                    {"language": q.language.slug if q.language else "", "topic": q.topic.slug if q.topic else "", "score_percent": q.score_percent}
                    for q in quizzes
                    if not language_slug or (q.language and q.language.slug == language_slug.lower().strip())
                ],
                "submissions": [
                    {"language": s.language.slug if s.language else "", "status": s.status, "passed": s.passed, "error_type": s.error_type}
                    for s in subs
                    if not language_slug or (s.language and s.language.slug == language_slug.lower().strip())
                ],
            },
            ensure_ascii=False,
        )

    @tool
    def get_weak_topics(language_slug: Optional[str] = None) -> str:
        """Return weak, improving, and strong topics identified for the student."""
        return json.dumps(get_weak_and_strong_topics(db, student_id, language_slug=language_slug), ensure_ascii=False)

    @tool
    def retrieve_learning_material(query: str, language_slug: str, topic_slug: Optional[str] = None) -> str:
        """Search the ChromaDB programming knowledge base filtered by language and optional topic."""
        docs = _retrieve_kb(query, language_slug=language_slug, topic_slug=topic_slug, n_results=3)
        return json.dumps(docs, ensure_ascii=False)

    @tool
    def generate_quiz(language_slug: str, topic_slug: Optional[str] = None, difficulty: Optional[str] = None, num_questions: int = 3) -> str:
        """Generate an adaptive quiz tailored to the student's level, history, and weak topics."""
        quiz = generate_adaptive_quiz(
            db=db,
            student_id=student_id,
            language_slug=language_slug,
            topic_slug=topic_slug,
            difficulty=difficulty,
            num_questions=max(1, min(5, num_questions)),
            student_level=student_level,
            use_ai_generation=False,  # avoid recursive LLM call inside tool loop
        )
        return json.dumps(quiz, ensure_ascii=False)

    @tool
    def execute_code(language_slug: str, source_code: str, stdin: str = "") -> str:
        """Execute student code safely inside the configured sandbox (Judge0 or Docker)."""
        result = execute_code_sandboxed(language_slug=language_slug, source_code=source_code, stdin=stdin)
        return json.dumps(result, ensure_ascii=False)

    @tool
    def evaluate_submission(language_slug: str, source_code: str, question_id: Optional[int] = None, topic_slug: Optional[str] = None) -> str:
        """Evaluate a coding submission against test cases (if available), save it, and update student memory."""
        sub = evaluate_and_save_submission(
            db=db,
            student_id=student_id,
            language_slug=language_slug,
            source_code=source_code,
            question_id=question_id,
            topic_slug=topic_slug,
        )
        return json.dumps(
            {
                "submission_id": sub.id,
                "status": sub.status,
                "passed": sub.passed,
                "score_percent": sub.score_percent,
                "error_type": sub.error_type,
                "feedback": sub.ai_feedback,
                "test_results": sub.test_results_json,
            },
            ensure_ascii=False,
        )

    @tool
    def save_learning_event(event_type: str, summary: str, language_slug: Optional[str] = None, topic_slug: Optional[str] = None, evidence_score: Optional[float] = None) -> str:
        """Save a meaningful episodic learning event (struggle, quiz_score, exercise_passed, explanation_request, etc.)."""
        rec, created = _save_event(
            db=db,
            student_id=student_id,
            event_type=event_type,
            summary=summary,
            language_slug=language_slug,
            topic_slug=topic_slug,
            session_id=session_id,
            evidence_score=evidence_score,
        )
        return json.dumps({"saved": created, "id": rec.id, "summary": rec.summary}, ensure_ascii=False)

    @tool
    def update_semantic_memory(language_slug: str, topic_slug: str, signal: str, observed_score: Optional[float] = None, statement: Optional[str] = None) -> str:
        """Update generalized semantic belief about the student's mastery or preference (signal: struggle|success|improving|preference|readiness)."""
        rec = _update_sem(
            db=db,
            student_id=student_id,
            language_slug=language_slug,
            topic_slug=topic_slug,
            observed_score=observed_score,
            signal=signal,
            statement=statement,
            reason="Updated by LangGraph tutor agent tool call",
        )
        return json.dumps(
            {"id": rec.id, "status": rec.status, "mastery_score": rec.mastery_score, "statement": rec.statement, "confidence": rec.confidence},
            ensure_ascii=False,
        )

    @tool
    def recommend_next_topic(language_slug: Optional[str] = None) -> str:
        """Recommend the best next topic, revision focus, and difficulty level using the student's memory."""
        return json.dumps(recommend_next_topic_data(db, student_id, language_slug=language_slug), ensure_ascii=False)

    tools = [
        get_student_memory,
        get_learning_history,
        get_weak_topics,
        retrieve_learning_material,
        generate_quiz,
        save_learning_event,
        update_semantic_memory,
        recommend_next_topic,
    ]
    if include_code_execution:
        tools.extend([execute_code, evaluate_submission])
    return tools
