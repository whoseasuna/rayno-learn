"""Practice sessions and shared attempt endpoints."""
from __future__ import annotations

import random
from datetime import timedelta
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import (
    Attempt,
    AttemptAnswer,
    Bookmark,
    Chapter,
    Question,
    Subject,
    Test,
    User,
)
from ..schemas import AnswerIn, PracticeStartIn
from ..services import attempts as attempt_service
from ..services.entitlements import require_feature, require_question_quota

router = APIRouter(prefix="/api/v1", tags=["practice"])


def _get_attempt(db: Session, attempt_id: str, user: User) -> Attempt:
    attempt = db.get(Attempt, attempt_id)
    if not attempt or attempt.user_id != user.id:
        raise HTTPException(404, "Attempt not found")
    attempt_service.auto_submit_if_expired(db, attempt, user)
    return attempt


@router.post("/practice/sessions", status_code=201)
def start_practice(payload: PracticeStartIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    active = db.execute(
        select(Attempt).where(
            Attempt.user_id == user.id, Attempt.kind == "practice", Attempt.status == "in_progress"
        ).order_by(Attempt.created_at.desc())
    ).scalar_one_or_none()
    if active:
        attempt_service.auto_submit_if_expired(db, active, user)
        if active.status == "in_progress":
            return attempt_service.attempt_payload(db, active)

    if payload.revision_only:
        require_feature(db, user, "revision_mode")
        previous_answers = db.execute(
            select(AttemptAnswer.question_id)
            .join(Attempt, Attempt.id == AttemptAnswer.attempt_id)
            .where(Attempt.user_id == user.id, AttemptAnswer.is_correct.is_(False))
            .distinct()
        ).scalars().all()
        query = select(Question).where(
            Question.status == "approved", Question.id.in_(previous_answers) if previous_answers else False
        )
    else:
        query = select(Question).where(Question.status == "approved")
        if payload.subject_id:
            query = query.where(Question.subject_id == payload.subject_id)
        if payload.chapter_ids:
            query = query.where(Question.chapter_id.in_(payload.chapter_ids))
        if payload.topic_ids:
            query = query.where(Question.topic_id.in_(payload.topic_ids))
        if payload.difficulty:
            query = query.where(Question.difficulty == payload.difficulty)
        if payload.include_bookmarked:
            query = query.join(Bookmark, Bookmark.question_id == Question.id).where(Bookmark.user_id == user.id)

    candidates = db.execute(query.limit(2000)).scalars().all()
    if not candidates:
        raise HTTPException(404, "No approved questions match this selection yet")

    count = min(payload.count, len(candidates))
    require_question_quota(db, user, count)
    selected = random.sample(candidates, count)
    random.shuffle(selected)

    subject = db.get(Subject, payload.subject_id) if payload.subject_id else None
    attempt = Attempt(
        user_id=user.id,
        kind="practice",
        subject_id=payload.subject_id,
        title=f"{subject.name} practice" if subject else "Practice set",
        status="in_progress",
        question_order=[question.id for question in selected],
        snapshot={"questions": {q.id: attempt_service_question_snapshot(q) for q in selected}},
        config={
            "marking": {"correct": 1.0, "negative": 0.0, "unattempted": 0.0},
            "timed_minutes": payload.timed_minutes,
        },
        expires_at=(attempt_service.utcnow() + timedelta(minutes=payload.timed_minutes))
        if payload.timed_minutes
        else None,
    )
    db.add(attempt)
    db.commit()
    return attempt_service.attempt_payload(db, attempt)


def attempt_service_question_snapshot(question: Question) -> dict:
    from ..services.scoring import _question_snapshot

    return _question_snapshot(question)


@router.get("/practice/sessions/{attempt_id}")
def get_practice(attempt_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    attempt = _get_attempt(db, attempt_id, user)
    if attempt.kind != "practice":
        raise HTTPException(404, "Practice session not found")
    return attempt_service.attempt_payload(db, attempt)


@router.post("/attempts/{attempt_id}/answers")
def save_answer(attempt_id: str, payload: AnswerIn, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    attempt = _get_attempt(db, attempt_id, user)
    answer = attempt_service.upsert_answer(
        db,
        attempt,
        payload.question_id,
        payload.selected,
        payload.time_spent_seconds,
        payload.marked_for_review,
    )
    db.commit()
    return {"question_id": payload.question_id, "selected": answer.selected, "saved": True}


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(attempt_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    attempt = _get_attempt(db, attempt_id, user)
    if attempt.status != "submitted":
        attempt_service.submit(db, attempt, user)
        db.commit()
    return attempt_service.result_payload(db, attempt)


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    attempt = _get_attempt(db, attempt_id, user)
    return attempt_service.attempt_payload(db, attempt)


@router.get("/attempts/{attempt_id}/result")
def attempt_result(attempt_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    attempt = _get_attempt(db, attempt_id, user)
    if attempt.status == "in_progress":
        raise HTTPException(409, "Attempt is still in progress")
    if not attempt.result_released:
        raise HTTPException(403, "Results for this test have not been released yet")
    return attempt_service.result_payload(db, attempt)
