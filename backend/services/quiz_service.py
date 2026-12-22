"""Adaptive quiz generation, evaluation, and memory updating service."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.ai.llm import extract_text_content, get_chat_model
from backend.ai.memory import save_learning_event, update_semantic_memory
from backend.ai.rag import retrieve_learning_material
from backend.models import ProgrammingLanguage, ProgrammingTopic, Question, QuizAttempt, SemanticMemory
from backend.services.analytics_service import refresh_recommendations


def _resolve_difficulty(
    db: Session, student_id: int, language_slug: str, topic_slug: str, requested: Optional[str], fallback: str
) -> str:
    if requested:
        return requested
    mem = db.execute(
        select(SemanticMemory).where(
            SemanticMemory.student_id == student_id,
            SemanticMemory.memory_key == f"{language_slug}:{topic_slug}:mastery",
        )
    ).scalar_one_or_none()
    if mem:
        if mem.mastery_score >= 82 and mem.evidence_count >= 2:
            return "advanced"
        if mem.mastery_score >= 65:
            return "intermediate"
        return "beginner"
    return fallback or "beginner"


def _pick_adaptive_topic(db: Session, student_id: int, lang: ProgrammingLanguage) -> ProgrammingTopic:
    """Prefer weak topics if any, otherwise the first unmastered topic."""
    weak = db.execute(
        select(SemanticMemory)
        .where(
            SemanticMemory.student_id == student_id,
            SemanticMemory.language_slug == lang.slug,
            SemanticMemory.status.in_(["weak", "emerging"]),
            SemanticMemory.category != "preference",
        )
        .order_by(SemanticMemory.mastery_score)
        .limit(1)
    ).scalar_one_or_none()
    if weak and weak.topic_slug:
        t = db.execute(
            select(ProgrammingTopic).where(
                ProgrammingTopic.language_id == lang.id,
                ProgrammingTopic.slug == weak.topic_slug,
            )
        ).scalar_one_or_none()
        if t:
            return t

    return db.execute(
        select(ProgrammingTopic)
        .where(ProgrammingTopic.language_id == lang.id)
        .order_by(ProgrammingTopic.order_index)
        .limit(1)
    ).scalar_one()


def _try_generate_ai_questions(
    language_name: str,
    language_slug: str,
    topic_title: str,
    topic_slug: str,
    difficulty: str,
    count: int,
    question_types: list[str],
    rag_context: str,
) -> list[dict[str, Any]]:
    llm = get_chat_model(temperature=0.5, timeout=25.0, max_retries=1)
    if llm is None:
        return []

    prompt = f"""Generate {count} programming quiz questions as a JSON array ONLY (no markdown fences).
Language: {language_name}
Topic: {topic_title}
Difficulty: {difficulty}
Allowed question_type values: {question_types}

Use this reference material to stay accurate:
{rag_context[:1800]}

Each object MUST follow this exact schema:
{{
  "question_type": "mcq" | "predict_output" | "find_error",
  "title": "short title",
  "prompt": "question text",
  "code_snippet": "optional code snippet or null",
  "options": ["option A", "option B", "option C", "option D"],
  "correct_answer": "exact matching option text",
  "explanation": "clear beginner-friendly explanation",
  "hints": ["helpful hint before revealing answer"]
}}"""
    try:
        resp = llm.invoke(prompt)
        raw = extract_text_content(resp.content)
        raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
        items = json.loads(raw)
        if not isinstance(items, list):
            return []
        valid = []
        for it in items:
            if isinstance(it, dict) and it.get("prompt") and it.get("options") and it.get("correct_answer"):
                valid.append(it)
        return valid[:count]
    except Exception:
        return []


def generate_adaptive_quiz(
    db: Session,
    student_id: int,
    language_slug: str,
    topic_slug: Optional[str] = None,
    difficulty: Optional[str] = None,
    num_questions: int = 5,
    question_types: Optional[list[str]] = None,
    student_level: str = "beginner",
    use_ai_generation: bool = True,
) -> dict[str, Any]:
    lang = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.slug == language_slug.lower())).scalar_one_or_none()
    if not lang:
        raise ValueError(f"Unsupported language: {language_slug}")

    if topic_slug:
        topic = db.execute(
            select(ProgrammingTopic).where(
                ProgrammingTopic.language_id == lang.id,
                ProgrammingTopic.slug == topic_slug.lower(),
            )
        ).scalar_one_or_none()
        if not topic:
            raise ValueError(f"Unknown topic '{topic_slug}' for {lang.name}")
    else:
        topic = _pick_adaptive_topic(db, student_id, lang)

    target_diff = _resolve_difficulty(db, student_id, lang.slug, topic.slug, difficulty, student_level)
    types_filter = [t for t in (question_types or ["mcq", "predict_output", "find_error"]) if t]

    # 1. Fetch curated questions prioritizing exact topic & difficulty
    all_topic_q = db.execute(
        select(Question).where(
            Question.language_id == lang.id,
            Question.topic_id == topic.id,
            Question.question_type.in_(types_filter),
        )
    ).scalars().all()

    selected: list[Question] = sorted(
        all_topic_q,
        key=lambda q: (0 if q.difficulty == target_diff else 1, 0 if q.source != "ai_generated" else 1),
    )[:num_questions]

    # 2. If fewer than requested, generate adaptive questions via LLM (when configured)
    ai_generated_count = 0
    if use_ai_generation and len(selected) < num_questions:
        needed = num_questions - len(selected)
        rag_docs = retrieve_learning_material(topic.title, lang.slug, topic.slug, n_results=2)
        rag_ctx = "\n\n".join(d["content"] for d in rag_docs)
        ai_items = _try_generate_ai_questions(
            lang.name, lang.slug, topic.title, topic.slug, target_diff, needed, types_filter, rag_ctx
        )
        for it in ai_items:
            q = Question(
                language_id=lang.id,
                topic_id=topic.id,
                question_type=it.get("question_type", "mcq"),
                difficulty=target_diff,
                source="ai_generated",
                title=str(it.get("title", f"{topic.title} Question"))[:200],
                prompt=str(it["prompt"]),
                code_snippet=it.get("code_snippet"),
                options=list(it.get("options", [])),
                correct_answer=str(it["correct_answer"]),
                explanation=str(it.get("explanation", "")),
                hints=list(it.get("hints", [])),
            )
            db.add(q)
            db.flush()
            selected.append(q)
            ai_generated_count += 1
        if ai_generated_count:
            db.commit()

    # 3. Fill remaining slots from same language if still short (never mixing languages!)
    if len(selected) < num_questions:
        existing_ids = {q.id for q in selected}
        lang_more = db.execute(
            select(Question).where(
                Question.language_id == lang.id,
                Question.question_type.in_(types_filter),
            )
        ).scalars().all()
        for q in lang_more:
            if q.id not in existing_ids:
                selected.append(q)
                existing_ids.add(q.id)
                if len(selected) >= num_questions:
                    break

    topic_lookup = {
        t.id: (t.slug, t.title)
        for t in db.execute(select(ProgrammingTopic).where(ProgrammingTopic.language_id == lang.id)).scalars().all()
    }

    return {
        "language_slug": lang.slug,
        "language_name": lang.name,
        "topic_slug": topic.slug,
        "topic_title": topic.title,
        "difficulty": target_diff,
        "ai_generated_count": ai_generated_count,
        "questions": [
            {
                "id": q.id,
                "question_type": q.question_type,
                "difficulty": q.difficulty,
                "source": q.source,
                "title": q.title,
                "prompt": q.prompt,
                "code_snippet": q.code_snippet,
                "options": q.options or [],
                "hints": q.hints or [],
                "starter_code": q.starter_code,
                "topic_slug": topic_lookup.get(q.topic_id, (topic.slug, topic.title))[0],
                "topic_title": topic_lookup.get(q.topic_id, (topic.slug, topic.title))[1],
            }
            for q in selected
        ],
    }


def evaluate_quiz_submission(
    db: Session,
    student_id: int,
    language_slug: str,
    topic_slug: str,
    difficulty: str,
    answers: list[dict[str, Any]],
    duration_seconds: int = 0,
) -> dict[str, Any]:
    lang = db.execute(select(ProgrammingLanguage).where(ProgrammingLanguage.slug == language_slug.lower())).scalar_one_or_none()
    if not lang:
        raise ValueError(f"Unsupported language: {language_slug}")
    topic = db.execute(
        select(ProgrammingTopic).where(ProgrammingTopic.language_id == lang.id, ProgrammingTopic.slug == topic_slug.lower())
    ).scalar_one_or_none()
    if not topic:
        raise ValueError(f"Unknown topic '{topic_slug}' for {lang.name}")

    q_ids = [int(a["question_id"]) for a in answers]
    q_map = {q.id: q for q in db.execute(select(Question).where(Question.id.in_(q_ids))).scalars().all()}

    details = []
    correct_count = 0
    for ans in answers:
        qid = int(ans["question_id"])
        student_ans = str(ans.get("student_answer", "")).strip()
        q = q_map.get(qid)
        if not q:
            continue
        is_correct = student_ans.lower() == str(q.correct_answer).strip().lower()
        if is_correct:
            correct_count += 1
        details.append(
            {
                "question_id": q.id,
                "title": q.title,
                "question_type": q.question_type,
                "student_answer": student_ans,
                "correct_answer": q.correct_answer,
                "is_correct": is_correct,
                "explanation": q.explanation,
            }
        )

    total = max(1, len(details))
    score_percent = round((correct_count / total) * 100.0, 1)

    if score_percent >= 85:
        feedback = f"Excellent work! You scored {score_percent:.0f}% on {lang.name} {topic.title}. You're ready for tougher challenges."
    elif score_percent >= 60:
        feedback = f"Good progress ({score_percent:.0f}%) on {lang.name} {topic.title}. Review the missed explanations and try one more exercise."
    else:
        feedback = f"You scored {score_percent:.0f}% on {lang.name} {topic.title}. Don't worry — let's revisit the fundamentals step by step with hints."

    attempt = QuizAttempt(
        student_id=student_id,
        language_id=lang.id,
        topic_id=topic.id,
        difficulty=difficulty,
        total_questions=len(details),
        correct_answers=correct_count,
        score_percent=score_percent,
        details_json=details,
        feedback=feedback,
        duration_seconds=max(0, duration_seconds),
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    # Record episodic learning event + update semantic profile with evidence
    save_learning_event(
        db=db,
        student_id=student_id,
        event_type="quiz_score",
        summary=f"Scored {correct_count}/{len(details)} ({score_percent:.0f}%) on {lang.name} {topic.title} ({difficulty}) quiz.",
        language_slug=lang.slug,
        topic_slug=topic.slug,
        evidence_score=score_percent,
        importance=0.8 if score_percent < 60 or score_percent >= 85 else 0.65,
        metadata={"quiz_attempt_id": attempt.id, "difficulty": difficulty},
        dedup_window_minutes=0,
    )
    sem = update_semantic_memory(
        db=db,
        student_id=student_id,
        language_slug=lang.slug,
        topic_slug=topic.slug,
        observed_score=score_percent,
        reason=f"Quiz score {score_percent:.0f}% ({correct_count}/{len(details)})",
    )
    refresh_recommendations(db, student_id, focus_language=lang.slug)

    return {
        "attempt_id": attempt.id,
        "language_slug": lang.slug,
        "topic_slug": topic.slug,
        "topic_title": topic.title,
        "difficulty": difficulty,
        "total_questions": len(details),
        "correct_answers": correct_count,
        "score_percent": score_percent,
        "feedback": feedback,
        "details": details,
        "memory_update": {
            "status": sem.status,
            "mastery_score": sem.mastery_score,
            "statement": sem.statement,
            "confidence": sem.confidence,
        },
    }
