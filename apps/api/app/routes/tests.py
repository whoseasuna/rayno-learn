"""Test series: listing, start, attempt limits and server-side timing."""
from __future__ import annotations

import random
from datetime import timedelta
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Attempt, Question, Subject, Test, TestQuestion, User
from ..services import attempts as attempt_service
from ..services.entitlements import entitlements, plan_allows_test
from ..services.scoring import _question_snapshot

router = APIRouter(prefix="/api/v1/tests", tags=["tests"])


def _serialize_test(db: Session, test: Test, user: User, ent: Dict[str, Any]) -> Dict[str, Any]:
    count = db.execute(
        select(func.count(TestQuestion.id)).where(TestQuestion.test_id == test.id)
    ).scalar_one()
    taken = db.execute(
        select(func.count(Attempt.id)).where(
            Attempt.test_id == test.id, Attempt.user_id == user.id, Attempt.status == "submitted"
        )
    ).scalar_one()
    active = db.execute(
        select(Attempt).where(
            Attempt.test_id == test.id, Attempt.user_id == user.id, Attempt.status == "in_progress"
        )
    ).scalars().first()
    allowed = plan_allows_test(ent["limits"], test.plan_code)
    return {
        "id": test.id,
        "title": test.title,
        "description": test.description,
        "test_type": test.test_type,
        "duration_minutes": test.duration_minutes,
        "question_count": int(count),
        "correct_marks": test.correct_marks,
        "negative_marks": test.negative_marks,
        "availability_start": test.availability_start.isoformat() if test.availability_start else None,
        "availability_end": test.availability_end.isoformat() if test.availability_end else None,
        "attempt_limit": test.attempt_limit,
        "attempts_used": int(taken),
        "plan_code": test.plan_code,
        "requires_upgrade": not allowed,
        "result_released": test.publish_results,
        "solutions_released": test.release_solutions,
        "status": test.status,
        "syllabus_note": test.syllabus_note,
        "instructions": test.instructions,
        "in_progress_attempt_id": active.id if active else None,
    }


@router.get("")
def list_tests(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ent = entitlements(db, user)
    rows = db.execute(
        select(Test).where(Test.status == "published").order_by(Test.created_at.desc())
    ).scalars().all()
    return {"tests": [_serialize_test(db, test, user, ent) for test in rows]}


@router.get("/{test_id}")
def get_test(test_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    test = db.get(Test, test_id)
    if not test or test.status != "published":
        raise HTTPException(404, "Test not found")
    ent = entitlements(db, user)
    return _serialize_test(db, test, user, ent)


@router.post("/{test_id}/start", status_code=201)
def start_test(test_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    test = db.get(Test, test_id)
    if not test or test.status != "published":
        raise HTTPException(404, "Test not found")
    ent = entitlements(db, user)
    if not plan_allows_test(ent["limits"], test.plan_code):
        raise HTTPException(402, "Your current plan does not include this test")

    now = attempt_service.utcnow()
    if test.availability_start and attempt_service.aware(test.availability_start) > now:
        raise HTTPException(400, "This test is not open yet")
    if test.availability_end and attempt_service.aware(test.availability_end) < now:
        raise HTTPException(400, "The availability window for this test has closed")

    existing = db.execute(
        select(Attempt).where(
            Attempt.test_id == test.id, Attempt.user_id == user.id, Attempt.status == "in_progress"
        )
    ).scalars().first()
    if existing:
        attempt_service.auto_submit_if_expired(db, existing, user)
        if existing.status == "in_progress":
            return attempt_service.attempt_payload(db, existing)

    taken = db.execute(
        select(func.count(Attempt.id)).where(
            Attempt.test_id == test.id, Attempt.user_id == user.id, Attempt.status == "submitted"
        )
    ).scalar_one()
    if taken >= test.attempt_limit:
        raise HTTPException(409, "Attempt limit reached for this test")

    rows = db.execute(
        select(TestQuestion, Question)
        .join(Question, Question.id == TestQuestion.question_id)
        .where(TestQuestion.test_id == test.id, Question.status == "approved")
        .order_by(TestQuestion.position)
    ).all()
    questions = [question for _, question in rows]
    if not questions:
        raise HTTPException(409, "This test has no approved questions yet")
    if test.randomize_questions:
        random.shuffle(questions)

    dead_line = now + timedelta(minutes=test.duration_minutes)
    if test.availability_end:
        dead_line = min(dead_line, attempt_service.aware(test.availability_end))

    attempt = Attempt(
        user_id=user.id,
        kind="test",
        test_id=test.id,
        title=test.title,
        status="in_progress",
        question_order=[question.id for question in questions],
        snapshot={"questions": {q.id: _question_snapshot(q) for q in questions}},
        config={
            "marking": {
                "correct": test.correct_marks,
                "negative": test.negative_marks,
                "unattempted": test.unattempted_marks,
            },
            "randomize_options": test.randomize_options,
            "test_type": test.test_type,
        },
        started_at=now,
        expires_at=dead_line,
    )
    db.add(attempt)
    db.commit()
    return attempt_service.attempt_payload(db, attempt)
