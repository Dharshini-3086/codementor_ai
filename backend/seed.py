"""Idempotent database seeding for languages, topics, and question/exercise datasets."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.curriculum_data import LANGUAGES
from backend.models import ProgrammingLanguage, ProgrammingTopic, Question


def seed_curriculum(db: Session) -> dict[str, int]:
    """Ensure all 5 languages and 60 structured topics exist in the database."""
    lang_count = 0
    topic_count = 0

    for lang_data in LANGUAGES:
        lang = db.execute(
            select(ProgrammingLanguage).where(ProgrammingLanguage.slug == lang_data["slug"])
        ).scalar_one_or_none()

        if lang is None:
            lang = ProgrammingLanguage(
                slug=lang_data["slug"],
                name=lang_data["name"],
                description=lang_data["description"],
                file_extension=lang_data["file_extension"],
                judge0_language_id=lang_data["judge0_language_id"],
                starter_code=lang_data["starter_code"],
                display_order=lang_data["display_order"],
            )
            db.add(lang)
            db.flush()
            lang_count += 1

        for idx, (t_slug, t_title, t_desc, t_diff, t_prereqs, t_mins) in enumerate(lang_data["topics"], start=1):
            topic = db.execute(
                select(ProgrammingTopic).where(
                    ProgrammingTopic.language_id == lang.id,
                    ProgrammingTopic.slug == t_slug,
                )
            ).scalar_one_or_none()
            if topic is None:
                topic = ProgrammingTopic(
                    language_id=lang.id,
                    slug=t_slug,
                    title=t_title,
                    description=t_desc,
                    difficulty=t_diff,
                    order_index=idx,
                    prerequisites=t_prereqs,
                    estimated_minutes=t_mins,
                )
                db.add(topic)
                topic_count += 1

    db.commit()
    return {"languages_added": lang_count, "topics_added": topic_count}


def _load_json_items(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "items" in data:
        return data["items"]
    return data if isinstance(data, list) else []


def seed_questions(db: Session) -> int:
    """Load MBPP-style, HumanEval-style, and multi-language curated question bank idempotently."""
    lang_map = {l.slug: l for l in db.execute(select(ProgrammingLanguage)).scalars().all()}
    topic_map: dict[tuple[int, str], ProgrammingTopic] = {
        (t.language_id, t.slug): t for t in db.execute(select(ProgrammingTopic)).scalars().all()
    }

    dataset_files = [
        settings.datasets_dir / "mbpp_python_exercises.json",
        settings.datasets_dir / "humaneval_python_examples.json",
        settings.datasets_dir / "curated_question_bank.json",
    ]

    added = 0
    for fpath in dataset_files:
        for item in _load_json_items(fpath):
            ext_id = item.get("external_id")
            if ext_id:
                existing = db.execute(select(Question).where(Question.external_id == ext_id)).scalar_one_or_none()
                if existing:
                    continue

            lang = lang_map.get(item["language_slug"])
            if not lang:
                continue
            topic = topic_map.get((lang.id, item["topic_slug"]))
            if not topic:
                # Fall back to first topic of that language if slug differs
                continue

            q = Question(
                external_id=ext_id,
                language_id=lang.id,
                topic_id=topic.id,
                question_type=item["question_type"],
                difficulty=item.get("difficulty", "beginner"),
                source=item.get("source", "curated"),
                title=item["title"],
                prompt=item["prompt"],
                code_snippet=item.get("code_snippet"),
                options=item.get("options", []),
                correct_answer=item.get("correct_answer", ""),
                explanation=item.get("explanation", ""),
                hints=item.get("hints", []),
                starter_code=item.get("starter_code"),
                test_cases=item.get("test_cases", []),
            )
            db.add(q)
            added += 1

    db.commit()
    return added


def seed_all(db: Session) -> dict[str, int]:
    res = seed_curriculum(db)
    res["questions_added"] = seed_questions(db)
    return res
