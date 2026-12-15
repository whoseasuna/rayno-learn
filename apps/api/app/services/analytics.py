"""Student and admin analytics derived from verified attempt data."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Attempt,
    AttemptAnswer,
    Chapter,
    DifficultySnapshot,
    Question,
    QuestionReport,
    ReviewItem,
    Subject,
    Test,
    User,
)
from .entitlements import entitlements, get_timezone, local_today
from .streaks import streak_summary


def _subject_map(db: Session) -> Dict[str, str]:
    return {row.id: row.name for row in db.execute(select(Subject)).scalars().all()}


def _chapter_map(db: Session) -> Dict[str, str]:
    return {row.id: row.name for row in db.execute(select(Chapter)).scalars().all()}


def _submitted_attempts(db: Session, user_id: str, limit: int = 300) -> List[Attempt]:
    return db.execute(
        select(Attempt)
        .where(Attempt.user_id == user_id, Attempt.status == "submitted")
        .order_by(Attempt.submitted_at.desc())
        .limit(limit)
    ).scalars().all()


def student_overview(db: Session, user: User) -> Dict[str, Any]:
    attempts = _submitted_attempts(db, user.id, limit=300)
    subjects = _subject_map(db)
    chapters = _chapter_map(db)

    total_correct = total_incorrect = total_unattempted = 0
    total_time = 0
    by_subject: Dict[str, Dict[str, Any]] = {}
    by_chapter: Dict[str, Dict[str, Any]] = {}
    trend: Dict[str, Dict[str, Any]] = {}

    for attempt in attempts:
        total_correct += attempt.correct_count
        total_incorrect += attempt.incorrect_count
        total_unattempted += attempt.unattempted_count
        total_time += attempt.time_spent_seconds
        for question_id, question in (attempt.snapshot or {}).get("questions", {}).items():
            answer = next((a for a in attempt.answers if a.question_id == question_id), None)
            if answer is None or answer.is_correct is None:
                continue
            subject_id = question.get("subject_id")
            chapter_id = question.get("chapter_id")
            if subject_id:
                bucket = by_subject.setdefault(
                    subject_id, {"subject_id": subject_id, "name": subjects.get(subject_id, "Subject"),
                                 "attempted": 0, "correct": 0}
                )
                bucket["attempted"] += 1
                bucket["correct"] += int(bool(answer.is_correct))
            if chapter_id:
                bucket = by_chapter.setdefault(
                    chapter_id, {"chapter_id": chapter_id, "name": chapters.get(chapter_id, "Chapter"),
                                 "attempted": 0, "correct": 0}
                )
                bucket["attempted"] += 1
                bucket["correct"] += int(bool(answer.is_correct))
            if attempt.submitted_at:
                day = attempt.submitted_at.date().isoformat()
                row = trend.setdefault(day, {"date": day, "questions": 0, "correct": 0})
                row["questions"] += 1
                row["correct"] += int(bool(answer.is_correct))

    for bucket in list(by_subject.values()) + list(by_chapter.values()):
        bucket["accuracy"] = round(bucket["correct"] / bucket["attempted"] * 100, 1) if bucket["attempted"] else 0.0

    attempted = total_correct + total_incorrect
    streak = streak_summary(db, user)
    ent = entitlements(db, user)

    weak = sorted(
        [row for row in by_chapter.values() if row["attempted"] >= 3],
        key=lambda row: (row["accuracy"], -row["attempted"]),
    )[:5]
    strong = sorted(
        [row for row in by_chapter.values() if row["attempted"] >= 3],
        key=lambda row: (-row["accuracy"], -row["attempted"]),
    )[:3]

    recent = [
        {
            "attempt_id": attempt.id,
            "title": attempt.title,
            "kind": attempt.kind,
            "score": attempt.score,
            "max_score": attempt.max_score,
            "correct_count": attempt.correct_count,
            "incorrect_count": attempt.incorrect_count,
            "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        }
        for attempt in attempts[:8]
    ]

    return {
        "totals": {
            "questions_attempted": attempted,
            "correct": total_correct,
            "incorrect": total_incorrect,
            "unattempted": total_unattempted,
            "accuracy": round(total_correct / attempted * 100, 1) if attempted else 0.0,
            "tests_completed": sum(1 for attempt in attempts if attempt.kind == "test"),
            "practice_sessions": sum(1 for attempt in attempts if attempt.kind == "practice"),
            "time_spent_seconds": total_time,
        },
        "subjects": sorted(by_subject.values(), key=lambda row: row["name"]),
        "weak_chapters": weak,
        "strong_chapters": strong,
        "trend": sorted(trend.values(), key=lambda row: row["date"])[-30:],
        "recent_attempts": recent,
        "streak": streak,
        "entitlements": ent,
        "insufficient_data": attempted < 5,
    }


def chapter_heatmap(db: Session, user: User) -> Dict[str, Any]:
    overview = student_overview(db, user)
    return {
        "chapters": overview["weak_chapters"] + overview["strong_chapters"],
        "subjects": overview["subjects"],
    }


def admin_overview(db: Session) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    day_ago = now - timedelta(days=1)

    total_users = db.execute(select(func.count(User.id))).scalar_one()
    active_today = db.execute(
        select(func.count(func.distinct(Attempt.user_id))).where(Attempt.created_at >= day_ago)
    ).scalar_one()
    approved = db.execute(select(func.count(Question.id)).where(Question.status == "approved")).scalar_one()
    pending_reviews = db.execute(
        select(func.count(ReviewItem.id)).where(ReviewItem.status == "pending")
    ).scalar_one()
    active_tests = db.execute(select(func.count(Test.id)).where(Test.status == "published")).scalar_one()
    attempts = db.execute(
        select(func.count(Attempt.id)).where(Attempt.status == "submitted")
    ).scalar_one()
    open_reports = db.execute(
        select(func.count(QuestionReport.id)).where(QuestionReport.status == "open")
    ).scalar_one()
    return {
        "users": total_users,
        "active_users_24h": active_today,
        "approved_questions": approved,
        "pending_reviews": pending_reviews,
        "active_tests": active_tests,
        "submitted_attempts": attempts,
        "open_reports": open_reports,
    }


def difficulty_insights(db: Session, limit: int = 100) -> List[Dict[str, Any]]:
    rows = db.execute(
        select(Question, DifficultySnapshot)
        .outerjoin(DifficultySnapshot, DifficultySnapshot.question_id == Question.id)
        .where(Question.status != "archived")
        .order_by(Question.created_at.desc())
        .limit(limit)
    ).all()
    subjects = _subject_map(db)
    chapters = _chapter_map(db)
    insights = []
    for question, snapshot in rows:
        perceived = snapshot.average_rating if snapshot else 0.0
        measured = snapshot.measured_correct_rate if snapshot else None
        flag = None
        if snapshot and snapshot.rating_count >= 5:
            expected = {"easy": 1.8, "medium": 3.0, "hard": 4.2}.get(question.difficulty, 3.0)
            if abs(perceived - expected) >= 1.0:
                flag = "perceived_differs_from_expert"
            elif measured is not None and measured < 0.35:
                flag = "unusually_low_correct_rate"
        insights.append(
            {
                "question_id": question.id,
                "stem": question.stem[:160],
                "subject": subjects.get(question.subject_id, ""),
                "chapter": chapters.get(question.chapter_id or "", ""),
                "expert_difficulty": question.difficulty,
                "rating_count": snapshot.rating_count if snapshot else 0,
                "average_rating": perceived,
                "distribution": snapshot.rating_distribution if snapshot else {},
                "measured_correct_rate": measured,
                "median_time_seconds": snapshot.median_time_seconds if snapshot else None,
                "flag": flag,
                "sufficient_sample": bool(snapshot and snapshot.rating_count >= 5),
            }
        )
    return insights
