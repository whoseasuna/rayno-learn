"""Student-safe question serialisation helpers."""
from __future__ import annotations

from typing import Any, Dict

from ..models import Question


def serialize_question(question: Question, *, include_answer: bool = False,
                       subject_name: str = "", chapter_name: str = "") -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "id": question.id,
        "stem": question.stem,
        "question_type": question.question_type,
        "difficulty": question.difficulty,
        "options": question.options or [],
        "subject_id": question.subject_id,
        "chapter_id": question.chapter_id,
        "topic_id": question.topic_id,
        "subject_name": subject_name,
        "chapter_name": chapter_name,
        "is_ai_generated": question.is_ai_generated,
        "is_demo": question.is_demo,
        "source_title": question.source_title,
        "source_page": question.source_page,
    }
    if include_answer:
        data["correct_keys"] = question.correct_keys or []
        data["explanation"] = question.explanation
    return data


def snapshot_question(question_id: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    data = (snapshot or {}).get("questions", {}).get(question_id, {})
    return {
        "id": question_id,
        "stem": data.get("stem", ""),
        "options": data.get("options", []),
        "difficulty": data.get("difficulty", "medium"),
        "subject_id": data.get("subject_id"),
        "chapter_id": data.get("chapter_id"),
        "topic_id": data.get("topic_id"),
        "source_title": data.get("source_title"),
    }
