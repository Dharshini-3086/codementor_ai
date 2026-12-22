"""Pydantic request/response schemas for CodeMentor AI API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# --- Auth & Student ---
class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    skill_level: Literal["beginner", "intermediate", "advanced"] = "beginner"
    explanation_style: Literal["simple", "balanced", "concise"] = "simple"
    preferred_language: str = "python"


class LoginRequest(BaseModel):
    username_or_email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class StudentProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    full_name: str
    skill_level: str
    explanation_style: str
    preferred_language: str
    daily_goal_minutes: int
    created_at: datetime
    last_login_at: Optional[datetime] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    student: StudentProfile


class UpdateSettingsRequest(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=120)
    skill_level: Optional[Literal["beginner", "intermediate", "advanced"]] = None
    explanation_style: Optional[Literal["simple", "balanced", "concise"]] = None
    preferred_language: Optional[str] = None
    daily_goal_minutes: Optional[int] = Field(None, ge=5, le=480)


# --- Curriculum ---
class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    description: str
    difficulty: str
    order_index: int
    prerequisites: list[str]
    estimated_minutes: int
    mastery_score: Optional[float] = None
    status: str = "not_started"


class LanguageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    description: str
    file_extension: str
    judge0_language_id: int
    starter_code: str
    display_order: int
    topic_count: int = 0


# --- Tutor Chat ---
class TutorChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    language_slug: str = "python"
    topic_slug: Optional[str] = None
    session_id: Optional[int] = None


class TutorChatResponse(BaseModel):
    session_id: int
    reply: str
    language_slug: str
    topic_slug: Optional[str] = None
    intent: str
    llm_configured: bool
    llm_model_used: Optional[str] = None
    llm_error_category: Optional[str] = None
    used_fallback: bool = False
    tools_used: list[str]
    retrieved_memories: list[dict[str, Any]]
    retrieved_resources: list[dict[str, Any]]
    saved_events: list[str]
    memory_updates: list[str]
    recommended_next: Optional[dict[str, Any]] = None
    suggested_followups: list[str]


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    language_slug: Optional[str] = None
    topic_slug: Optional[str] = None
    metadata_json: dict[str, Any]
    created_at: datetime


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    summary: str
    language_slug: Optional[str] = None
    topic_slug: Optional[str] = None
    started_at: datetime
    last_activity_at: datetime
    message_count: int = 0


# --- Code Execution & Submissions ---
class CodeRunRequest(BaseModel):
    language_slug: str
    source_code: str = Field(..., min_length=1, max_length=50000)
    stdin: str = ""
    topic_slug: Optional[str] = None


class CodeSubmitRequest(BaseModel):
    language_slug: str
    source_code: str = Field(..., min_length=1, max_length=50000)
    question_id: Optional[int] = None
    topic_slug: Optional[str] = None
    stdin: str = ""


class CodeExecutionResult(BaseModel):
    configured: bool
    provider: str
    status: str
    stdout: str = ""
    stderr: str = ""
    compile_output: str = ""
    execution_time_ms: Optional[float] = None
    memory_kb: Optional[int] = None
    error_type: Optional[str] = None
    message: Optional[str] = None


class CodeSubmissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    language_slug: str
    topic_slug: Optional[str] = None
    question_id: Optional[int] = None
    status: str
    passed: bool
    score_percent: float
    stdout: str
    stderr: str
    compile_output: str
    execution_time_ms: Optional[float] = None
    memory_kb: Optional[int] = None
    error_type: Optional[str] = None
    ai_feedback: str
    test_results_json: list[dict[str, Any]]
    created_at: datetime


# --- Quizzes ---
class QuizGenerateRequest(BaseModel):
    language_slug: str = "python"
    topic_slug: Optional[str] = None
    difficulty: Optional[Literal["beginner", "intermediate", "advanced"]] = None
    num_questions: int = Field(5, ge=1, le=10)
    question_types: Optional[list[str]] = None
    use_ai_generation: bool = True


class QuizQuestionOut(BaseModel):
    id: int
    question_type: str
    difficulty: str
    source: str
    title: str
    prompt: str
    code_snippet: Optional[str] = None
    options: list[str]
    hints: list[str]
    starter_code: Optional[str] = None
    topic_slug: str
    topic_title: str


class QuizSubmitAnswer(BaseModel):
    question_id: int
    student_answer: str


class QuizSubmitRequest(BaseModel):
    language_slug: str
    topic_slug: str
    difficulty: str = "beginner"
    answers: list[QuizSubmitAnswer] = Field(..., min_length=1)
    duration_seconds: int = 0


# --- Memory ---
class EpisodicMemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: Optional[int] = None
    language_slug: Optional[str] = None
    topic_slug: Optional[str] = None
    event_type: str
    summary: str
    evidence_score: Optional[float] = None
    importance: float
    metadata_json: dict[str, Any]
    created_at: datetime


class SemanticMemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    memory_key: str
    category: str
    language_slug: Optional[str] = None
    topic_slug: Optional[str] = None
    statement: str
    mastery_score: float
    confidence: float
    evidence_count: int
    positive_evidence: int
    negative_evidence: int
    status: str
    history_json: list[dict[str, Any]]
    updated_at: datetime
