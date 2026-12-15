"""Attempt lifecycle: autosave, server-side timing, submission, result shaping."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Attempt, AttemptAnswer, Question, Test, User
from .scoring import score_attempt
from .streaks import evaluate_achievements, record_activity


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def is_expired(attempt: Attempt) -> bool:
    return bool(attempt.expires_at and aware(attempt.expires_at) <= utcnow())


def submit(db: Session, attempt: Attempt, user: User) -> Dict[str, Any]:
    """Score an attempt exactly once and record activity/achievements."""
    if attempt.status == "submitted":
        return {"already_submitted": True}

    answers = db.execute(select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id)).scalars().all()
    summary = score_attempt(db, attempt, answers)

    is_test = attempt.kind == "test"
    attempt.result_released = True
    if is_test and attempt.test_id:
        test = db.get(Test, attempt.test_id)
        if test is not None:
            attempt.result_released = bool(test.publish_results)

    record_activity(
        db,
        user,
        eligible_questions=attempt.correct_count + attempt.incorrect_count,
        correct_questions=attempt.correct_count,
        tests_completed=1 if is_test else 0,
    )
    unlocked = evaluate_achievements(db, user)

    from .scoring import refresh_difficulty_snapshot

    for answer in answers:
        if answer.is_correct is not None:
            refresh_difficulty_snapshot(db, answer.question_id)
    db.flush()
    summary["unlocked_achievements"] = unlocked
    summary["result_released"] = attempt.result_released
    return summary


def auto_submit_if_expired(db: Session, attempt: Attempt, user: User) -> bool:
    if attempt.status == "in_progress" and is_expired(attempt):
        submit(db, attempt, user)
        db.commit()
        return True
    return False


def remaining_seconds(attempt: Attempt) -> Optional[int]:
    if not attempt.expires_at:
        return None
    return max(0, int((aware(attempt.expires_at) - utcnow()).total_seconds()))


def attempt_questions(attempt: Attempt, *, include_answers: bool = False,
                      release_solutions: bool = False,
                      answer_map: Optional[Dict[str, AttemptAnswer]] = None) -> List[Dict[str, Any]]:
    snapshot = (attempt.snapshot or {}).get("questions", {})
    payload: List[Dict[str, Any]] = []
    for position, question_id in enumerate(attempt.question_order, start=1):
        data = snapshot.get(question_id, {})
        answer = (answer_map or {}).get(question_id)
        item = {
            "id": question_id,
            "position": position,
            "stem": data.get("stem", ""),
            "options": data.get("options", []),
            "difficulty": data.get("difficulty", "medium"),
            "question_type": data.get("question_type", "single_correct"),
            "chapter_id": data.get("chapter_id"),
            "subject_id": data.get("subject_id"),
            "source_title": data.get("source_title"),
            "selected": list(answer.selected) if answer else [],
            "marked_for_review": bool(answer.marked_for_review) if answer else False,
            "answered": bool(answer and answer.selected),
        }
        if include_answers:
            item["is_correct"] = answer.is_correct if answer else None
            if release_solutions:
                item["correct_keys"] = data.get("correct_keys", [])
                item["explanation"] = data.get("explanation")
        payload.append(item)
    return payload


def attempt_payload(db: Session, attempt: Attempt, *, include_answers: bool = False) -> Dict[str, Any]:
    answers = db.execute(select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id)).scalars().all()
    answer_map = {answer.question_id: answer for answer in answers}
    test = db.get(Test, attempt.test_id) if attempt.test_id else None
    release_solutions = bool(test.release_solutions) if test else attempt.kind == "practice"
    return {
        "id": attempt.id,
        "title": attempt.title,
        "kind": attempt.kind,
        "status": attempt.status,
        "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
        "expires_at": attempt.expires_at.isoformat() if attempt.expires_at else None,
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "remaining_seconds": remaining_seconds(attempt),
        "score": attempt.score,
        "max_score": attempt.max_score,
        "correct_count": attempt.correct_count,
        "incorrect_count": attempt.incorrect_count,
        "unattempted_count": attempt.unattempted_count,
        "time_spent_seconds": attempt.time_spent_seconds,
        "result_released": attempt.result_released,
        "release_solutions": release_solutions,
        "marking": (attempt.config or {}).get("marking", {}),
        "questions": attempt_questions(
            attempt,
            include_answers=include_answers and attempt.status == "submitted",
            release_solutions=release_solutions,
            answer_map=answer_map,
        ),
    }


def upsert_answer(db: Session, attempt: Attempt, question_id: str, selected: List[str],
                  time_spent_seconds: int = 0, marked_for_review: bool = False) -> AttemptAnswer:
    from fastapi import HTTPException

    if attempt.status != "in_progress":
        raise HTTPException(409, "Attempt is already submitted")
    if is_expired(attempt):
        raise HTTPException(409, "Time is up for this attempt")
    if question_id not in attempt.question_order:
        raise HTTPException(400, "Question does not belong to this attempt")

    question_data = (attempt.snapshot or {}).get("questions", {}).get(question_id, {})
    valid_keys = {str(option.get("key", "")).upper() for option in question_data.get("options", [])}
    if selected and not set(selected).issubset(valid_keys):
        raise HTTPException(400, "Selected option does not belong to this question")

    answer = db.execute(
        select(AttemptAnswer).where(
            AttemptAnswer.attempt_id == attempt.id, AttemptAnswer.question_id == question_id
        )
    ).scalar_one_or_none()
    if not answer:
        answer = AttemptAnswer(attempt_id=attempt.id, question_id=question_id)
        db.add(answer)
    answer.selected = selected
    answer.marked_for_review = marked_for_review
    answer.time_spent_seconds = max(answer.time_spent_seconds or 0, min(time_spent_seconds, 7200))
    db.flush()
    return answer


def result_payload(db: Session, attempt: Attempt) -> Dict[str, Any]:
    """Detailed result. Solutions are only included when the release rules allow it."""
    data = attempt_payload(db, attempt, include_answers=True)
    questions = data["questions"]
    attempted = attempt.correct_count + attempt.incorrect_count
    data["accuracy"] = round(attempt.correct_count / attempted * 100, 1) if attempted else 0.0
    data["subject_breakdown"] = _breakdown(questions, "subject_id")
    data["chapter_breakdown"] = _breakdown(questions, "chapter_id")
    return data


def _breakdown(questions: List[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
    buckets: Dict[str, Dict[str, Any]] = {}
    for question in questions:
        identifier = question.get(key)
        if not identifier:
            continue
        bucket = buckets.setdefault(identifier, {"id": identifier, "attempted": 0, "correct": 0})
        bucket["attempted"] += 1
        bucket["correct"] += int(question.get("is_correct") is True)
    for bucket in buckets.values():
        bucket["accuracy"] = round(bucket["correct"] / bucket["attempted"] * 100, 1) if bucket["attempted"] else 0.0
    return list(buckets.values())
