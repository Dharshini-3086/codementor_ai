"""SQLAlchemy ORM models for all CodeMentor AI tables.

Includes all 10 required tables with proper PKs, FKs, timestamps, and indexes:
- students
- programming_languages
- programming_topics
- learning_sessions
- questions
- quiz_attempts
- coding_submissions
- episodic_memories
- semantic_memories
- recommendations
Plus chat_messages for persistent multi-session conversation history.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    skill_level: Mapped[str] = mapped_column(String(32), default="beginner", nullable=False)
    explanation_style: Mapped[str] = mapped_column(String(32), default="simple", nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(32), default="python", nullable=False)
    daily_goal_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    sessions: Mapped[list["LearningSession"]] = relationship(back_populates="student", cascade="all, delete-orphan")
    quiz_attempts: Mapped[list["QuizAttempt"]] = relationship(back_populates="student", cascade="all, delete-orphan")
    submissions: Mapped[list["CodingSubmission"]] = relationship(back_populates="student", cascade="all, delete-orphan")
    episodic_memories: Mapped[list["EpisodicMemory"]] = relationship(back_populates="student", cascade="all, delete-orphan")
    semantic_memories: Mapped[list["SemanticMemory"]] = relationship(back_populates="student", cascade="all, delete-orphan")
    recommendations: Mapped[list["Recommendation"]] = relationship(back_populates="student", cascade="all, delete-orphan")


class ProgrammingLanguage(Base):
    __tablename__ = "programming_languages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    file_extension: Mapped[str] = mapped_column(String(16), nullable=False)
    judge0_language_id: Mapped[int] = mapped_column(Integer, nullable=False)
    starter_code: Mapped[str] = mapped_column(Text, default="", nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    topics: Mapped[list["ProgrammingTopic"]] = relationship(
        back_populates="language", cascade="all, delete-orphan", order_by="ProgrammingTopic.order_index"
    )


class ProgrammingTopic(Base):
    __tablename__ = "programming_topics"
    __table_args__ = (
        UniqueConstraint("language_id", "slug", name="uq_topic_language_slug"),
        Index("ix_topics_lang_order", "language_id", "order_index"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    language_id: Mapped[int] = mapped_column(ForeignKey("programming_languages.id", ondelete="CASCADE"), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    difficulty: Mapped[str] = mapped_column(String(32), default="beginner", nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prerequisites: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=25, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    language: Mapped["ProgrammingLanguage"] = relationship(back_populates="topics")


class LearningSession(Base):
    __tablename__ = "learning_sessions"
    __table_args__ = (Index("ix_sessions_student_started", "student_id", "started_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    language_id: Mapped[Optional[int]] = mapped_column(ForeignKey("programming_languages.id", ondelete="SET NULL"), nullable=True)
    topic_id: Mapped[Optional[int]] = mapped_column(ForeignKey("programming_topics.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(160), default="Tutor Session", nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    student: Mapped["Student"] = relationship(back_populates="sessions")
    language: Mapped[Optional["ProgrammingLanguage"]] = relationship()
    topic: Mapped[Optional["ProgrammingTopic"]] = relationship()
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="ChatMessage.created_at"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_session_created", "session_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("learning_sessions.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(24), nullable=False)  # user | assistant | system
    content: Mapped[str] = mapped_column(Text, nullable=False)
    language_slug: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    topic_slug: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    session: Mapped["LearningSession"] = relationship(back_populates="messages")


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        Index("ix_questions_lang_topic_diff", "language_id", "topic_id", "difficulty"),
        Index("ix_questions_type", "question_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(120), unique=True, nullable=True, index=True)
    language_id: Mapped[int] = mapped_column(ForeignKey("programming_languages.id", ondelete="CASCADE"), nullable=False)
    topic_id: Mapped[int] = mapped_column(ForeignKey("programming_topics.id", ondelete="CASCADE"), nullable=False)
    question_type: Mapped[str] = mapped_column(String(32), nullable=False)  # mcq | predict_output | find_error | coding
    difficulty: Mapped[str] = mapped_column(String(32), default="beginner", nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="curated", nullable=False)  # mbpp_curated | humaneval_curated | curated | ai_generated
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    code_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    options: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    correct_answer: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    hints: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    starter_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    test_cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    language: Mapped["ProgrammingLanguage"] = relationship()
    topic: Mapped["ProgrammingTopic"] = relationship()


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (Index("ix_quiz_student_lang_topic", "student_id", "language_id", "topic_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    language_id: Mapped[int] = mapped_column(ForeignKey("programming_languages.id", ondelete="CASCADE"), nullable=False)
    topic_id: Mapped[int] = mapped_column(ForeignKey("programming_topics.id", ondelete="CASCADE"), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(32), default="beginner", nullable=False)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False)
    correct_answers: Mapped[int] = mapped_column(Integer, nullable=False)
    score_percent: Mapped[float] = mapped_column(Float, nullable=False)
    details_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    feedback: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    student: Mapped["Student"] = relationship(back_populates="quiz_attempts")
    language: Mapped["ProgrammingLanguage"] = relationship()
    topic: Mapped["ProgrammingTopic"] = relationship()


class CodingSubmission(Base):
    __tablename__ = "coding_submissions"
    __table_args__ = (Index("ix_submissions_student_lang_topic", "student_id", "language_id", "topic_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    language_id: Mapped[int] = mapped_column(ForeignKey("programming_languages.id", ondelete="CASCADE"), nullable=False)
    topic_id: Mapped[Optional[int]] = mapped_column(ForeignKey("programming_topics.id", ondelete="SET NULL"), nullable=True)
    question_id: Mapped[Optional[int]] = mapped_column(ForeignKey("questions.id", ondelete="SET NULL"), nullable=True)
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    stdin: Mapped[str] = mapped_column(Text, default="", nullable=False)
    stdout: Mapped[str] = mapped_column(Text, default="", nullable=False)
    stderr: Mapped[str] = mapped_column(Text, default="", nullable=False)
    compile_output: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(48), nullable=False)  # passed | failed | error | compile_error | timeout | not_configured
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    score_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    execution_time_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    memory_kb: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ai_feedback: Mapped[str] = mapped_column(Text, default="", nullable=False)
    test_results_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    student: Mapped["Student"] = relationship(back_populates="submissions")
    language: Mapped["ProgrammingLanguage"] = relationship()
    topic: Mapped[Optional["ProgrammingTopic"]] = relationship()
    question: Mapped[Optional["Question"]] = relationship()


class EpisodicMemory(Base):
    """Individual timestamped learning events strictly scoped to a student."""

    __tablename__ = "episodic_memories"
    __table_args__ = (
        Index("ix_episodic_student_lang_topic", "student_id", "language_slug", "topic_slug"),
        Index("ix_episodic_student_created", "student_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id: Mapped[Optional[int]] = mapped_column(ForeignKey("learning_sessions.id", ondelete="SET NULL"), nullable=True)
    language_slug: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    topic_slug: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    # event_type examples: struggle, quiz_score, exercise_passed, exercise_failed, explanation_request, concept_mastery, debugging
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # 0..100 when quantitative
    importance: Mapped[float] = mapped_column(Float, default=0.6, nullable=False)  # 0..1
    vector_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    student: Mapped["Student"] = relationship(back_populates="episodic_memories")


class SemanticMemory(Base):
    """Generalized, evidence-updated beliefs about a student's knowledge & preferences."""

    __tablename__ = "semantic_memories"
    __table_args__ = (
        UniqueConstraint("student_id", "memory_key", name="uq_semantic_student_key"),
        Index("ix_semantic_student_lang_cat", "student_id", "language_slug", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    memory_key: Mapped[str] = mapped_column(String(160), nullable=False)  # canonical dedup key, e.g. python:loops:mastery
    category: Mapped[str] = mapped_column(String(32), nullable=False)  # mastery | weakness | strength | preference | readiness
    language_slug: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    topic_slug: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    mastery_score: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)  # rolling 0..100
    confidence: Mapped[float] = mapped_column(Float, default=0.35, nullable=False)  # 0..1 grows with evidence
    evidence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    positive_evidence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    negative_evidence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="emerging", nullable=False)
    # status: emerging | weak | improving | strong | preference | ready
    vector_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    student: Mapped["Student"] = relationship(back_populates="semantic_memories")


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (Index("ix_recs_student_active", "student_id", "is_dismissed", "priority"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    language_slug: Mapped[str] = mapped_column(String(32), nullable=False)
    topic_slug: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    rec_type: Mapped[str] = mapped_column(String(32), nullable=False)  # next_topic | revision | practice | difficulty
    difficulty: Mapped[str] = mapped_column(String(32), default="beginner", nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_dismissed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    student: Mapped["Student"] = relationship(back_populates="recommendations")
