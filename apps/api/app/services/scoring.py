"""Server-side scoring for practice sessions and timed tests."""
from __future__ import annotations

import statistics
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Attempt, AttemptAnswer, Question


def _question_snapshot(question: Question) -> Dict[str, Any]:
    return {
        "id": question.id,
        "stem": question.stem,
        "question_type": question.question_type,
        "difficulty": question.difficulty,
        "options": question.options or [],
        "correct_keys": question.correct_keys or [],
        "explanation": question.explanation,
        "subject_id": question.subject_id,
        "chapter_id": question.chapter_id,
        "topic_id": question.topic_id,
        "source_title": question.source_title,
        "source_page": question.source_page,
    }


def build_snapshot(questions: Iterable[Question]) -> Dict[str, Any]:
    return {"questions": {q.id: _question_snapshot(q) for q in questions}}


def is_answer_correct(selected: List[str], correct: List[str]) -> bool:
    if not selected or not correct:
        return False
    return {str(s).upper() for s in selected} == {str(c).upper() for c in correct}


def score_attempt(db: Session, attempt: Attempt, answers: List[AttemptAnswer]) -> Dict[str, Any]:
    snapshot = attempt.snapshot or {}
    questions: Dict[str, Any] = snapshot.get("questions", {})
    marking = attempt.config.get("marking", {}) if attempt.config else {}
    correct_marks = float(marking.get("correct", 1.0))
    negative_marks = float(marking.get("negative", 0.0))

    correct = incorrect = unattempted = 0
    score = 0.0
    details: List[Dict[str, Any]] = []

    for question_id in attempt.question_order:
        question = questions.get(question_id, {})
        answer = next((a for a in answers if a.question_id == question_id), None)
        selected = list(answer.selected) if answer and answer.selected else []
        correct_keys = list(question.get("correct_keys", []))
        if not selected:
            unattempted += 1
            is_correct: Optional[bool] = None
            score += float(marking.get("unattempted", 0.0))
        elif is_answer_correct(selected, correct_keys):
            correct += 1
            is_correct = True
            score += correct_marks
        else:
            incorrect += 1
            is_correct = False
            score -= negative_marks
        if answer:
            answer.is_correct = is_correct
        details.append(
            {
                "question_id": question_id,
                "selected": selected,
                "correct_keys": correct_keys,
                "is_correct": is_correct,
                "time_spent_seconds": answer.time_spent_seconds if answer else 0,
            }
        )

    attempt.correct_count = correct
    attempt.incorrect_count = incorrect
    attempt.unattempted_count = unattempted
    attempt.score = round(score, 2)
    attempt.max_score = round(correct_marks * len(attempt.question_order), 2)
    attempt.time_spent_seconds = sum((a.time_spent_seconds or 0) for a in answers)
    attempt.status = "submitted"
    attempt.submitted_at = datetime.now(timezone.utc)
    db.flush()

    return {
        "attempt_id": attempt.id,
        "score": attempt.score,
        "max_score": attempt.max_score,
        "accuracy": round(correct / max(1, correct + incorrect) * 100, 1),
        "correct_count": correct,
        "incorrect_count": incorrect,
        "unattempted_count": unattempted,
        "time_spent_seconds": attempt.time_spent_seconds,
        "details": details,
    }


def refresh_difficulty_snapshot(db: Session, question_id: str, min_sample: int = 5) -> None:
    """Recompute perceived difficulty + measured performance for a question."""
    from ..models import DifficultyRating, DifficultySnapshot

    ratings = db.execute(
        select(DifficultyRating.rating).where(DifficultyRating.question_id == question_id)
    ).scalars().all()
    attempt_rows = db.execute(
        select(AttemptAnswer.is_correct, AttemptAnswer.time_spent_seconds)
        .join(Attempt, Attempt.id == AttemptAnswer.attempt_id)
        .where(AttemptAnswer.question_id == question_id, Attempt.status == "submitted")
    ).all()

    answered = [row for row in attempt_rows if row.is_correct is not None]
    correct_rate = (
        sum(1 for row in answered if row.is_correct) / len(answered) if answered else None
    )
    times = [row.time_spent_seconds for row in answered if (row.time_spent_seconds or 0) > 0]
    distribution: Dict[str, int] = {str(i): 0 for i in range(1, 6)}
    for rating in ratings:
        distribution[str(rating)] = distribution.get(str(rating), 0) + 1

    snapshot = db.get(DifficultySnapshot, question_id)
    if not snapshot:
        snapshot = DifficultySnapshot(question_id=question_id)
        db.add(snapshot)
    snapshot.rating_count = len(ratings)
    snapshot.average_rating = round(statistics.mean(ratings), 2) if ratings else 0.0
    snapshot.rating_distribution = distribution
    snapshot.measured_correct_rate = correct_rate
    snapshot.median_time_seconds = statistics.median(times) if times else None
    snapshot.calculated_at = datetime.now(timezone.utc)
    db.flush()
