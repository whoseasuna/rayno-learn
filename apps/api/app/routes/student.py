"""Student-facing routes: dashboard, catalogue, motivation, community, reports."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import (
    Announcement,
    Attempt,
    AttemptAnswer,
    Bookmark,
    Chapter,
    CommunitySubmission,
    DifficultyRating,
    DifficultySnapshot,
    LeaderboardPreference,
    Plan,
    Question,
    QuestionReport,
    StudentProfile,
    Subject,
    Topic,
    User,
    UserStreak,
)
from ..schemas import (
    LeaderboardPrefIn,
    ProfileUpdateIn,
    RatingIn,
    ReportIn,
    SubmissionIn,
)
from ..security import RateLimiter
from ..services import leaderboard as lb
from ..services.analytics import student_overview
from ..services.entitlements import entitlements, get_timezone, local_today
from ..services.questions import serialize_question
from ..services.scoring import refresh_difficulty_snapshot
from ..services.streaks import (
    achievements_payload,
    get_or_create_streak,
    streak_summary,
)
from ..services.users import serialize_user

router = APIRouter(prefix="/api/v1", tags=["student"])

report_limiter = RateLimiter(max_events=10, window_seconds=3600)
rating_limiter = RateLimiter(max_events=60, window_seconds=3600)


# --------------------------------------------------------------------------- #
# Profile & dashboard
# --------------------------------------------------------------------------- #
@router.patch("/me")
def update_profile(payload: ProfileUpdateIn, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    profile = db.get(StudentProfile, user.id)
    if not profile:
        profile = StudentProfile(user_id=user.id)
        db.add(profile)
    if payload.timezone:
        try:
            from zoneinfo import ZoneInfo

            ZoneInfo(payload.timezone)
            profile.timezone = payload.timezone
        except Exception:
            raise HTTPException(400, "Invalid timezone")
    if payload.daily_goal is not None:
        profile.daily_goal = payload.daily_goal
        streak = get_or_create_streak(db, user)
        streak.daily_goal = payload.daily_goal
    if payload.target_exam_date is not None:
        profile.target_exam_date = payload.target_exam_date
    db.commit()
    return {"user": serialize_user(user), "entitlements": entitlements(db, user)}


@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    overview = student_overview(db, user)
    streak = streak_summary(db, user)
    ent = entitlements(db, user)
    announcements = db.execute(
        select(Announcement).where(Announcement.active.is_(True)).order_by(Announcement.created_at.desc()).limit(5)
    ).scalars().all()

    prefs = db.get(LeaderboardPreference, user.id)
    rank = lb.my_rank(db, user, "weekly")
    achievements = achievements_payload(db, user)["achievements"]
    rating_rows = db.execute(
        select(DifficultyRating.rating).where(DifficultyRating.user_id == user.id)
    ).scalars().all()
    feedback = Counter()
    for value in rating_rows:
        feedback["easy" if value <= 2 else "just_right" if value == 3 else "hard"] += 1

    subjects = db.execute(select(Subject).where(Subject.is_active.is_(True)).order_by(Subject.order)).scalars().all()
    subject_progress = {row["subject_id"]: row for row in overview["subjects"]}

    return {
        "user": serialize_user(user),
        "entitlements": ent,
        "overview": overview["totals"],
        "streak": streak,
        "today": {
            "date": local_today(streak["timezone"]).isoformat(),
            "questions": streak["today_questions"],
            "goal": streak["daily_goal"],
            "progress": min(100, round(streak["today_questions"] / max(1, streak["daily_goal"]) * 100)),
        },
        "subjects": [
            {
                "id": subject.id,
                "name": subject.name,
                "attempted": subject_progress.get(subject.id, {}).get("attempted", 0),
                "accuracy": subject_progress.get(subject.id, {}).get("accuracy", 0.0),
            }
            for subject in subjects
        ],
        "weak_chapters": overview["weak_chapters"],
        "trend": overview["trend"],
        "recent_attempts": overview["recent_attempts"],
        "leaderboard": {
            "opted_in": bool(prefs.opted_in) if prefs else False,
            "rank": rank["rank"],
            "points": rank["points"],
            "movement": 0,
            "cached_now": datetime.now(timezone.utc).isoformat(),
        },
        "achievements": {
            "unlocked": sum(1 for item in achievements if item["unlocked"]),
            "total": len(achievements),
            "recent": [item for item in achievements if item["unlocked"]][-3:],
        },
        "difficulty_feedback": {
            "easy": feedback.get("easy", 0),
            "just_right": feedback.get("just_right", 0),
            "hard": feedback.get("hard", 0),
        },
        "announcements": [
            {"id": item.id, "title": item.title, "body": item.body,
             "created_at": item.created_at.isoformat() if item.created_at else None}
            for item in announcements
        ],
        "insufficient_data": overview["insufficient_data"],
    }


# --------------------------------------------------------------------------- #
# Catalogue
# --------------------------------------------------------------------------- #
@router.get("/subjects")
def subjects(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    subject_rows = db.execute(select(Subject).where(Subject.is_active.is_(True)).order_by(Subject.order)).scalars().all()
    chapter_rows = db.execute(select(Chapter).where(Chapter.is_active.is_(True)).order_by(Chapter.order)).scalars().all()
    topic_rows = db.execute(select(Topic).where(Topic.is_active.is_(True))).scalars().all()
    counts = dict(
        db.execute(
            select(Question.chapter_id, func.count(Question.id))
            .where(Question.status == "approved")
            .group_by(Question.chapter_id)
        ).all()
    )
    topics_by_chapter: dict = {}
    for topic in topic_rows:
        topics_by_chapter.setdefault(topic.chapter_id, []).append({"id": topic.id, "name": topic.name})

    payload = []
    for subject in subject_rows:
        chapters = [
            {
                "id": chapter.id,
                "name": chapter.name,
                "question_count": int(counts.get(chapter.id, 0)),
                "topics": topics_by_chapter.get(chapter.id, []),
            }
            for chapter in chapter_rows
            if chapter.subject_id == subject.id
        ]
        payload.append(
            {
                "id": subject.id,
                "name": subject.name,
                "code": subject.code,
                "chapters": chapters,
                "question_count": sum(chapter["question_count"] for chapter in chapters),
            }
        )
    return {"subjects": payload}


@router.get("/plans")
def plans(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(select(Plan).where(Plan.active.is_(True)).order_by(Plan.sort_order)).scalars().all()
    ent = entitlements(db, user)
    return {
        "plans": [
            {
                "id": plan.id,
                "code": plan.code,
                "name": plan.name,
                "price_cents": plan.price_cents,
                "currency": plan.currency,
                "duration_days": plan.duration_days,
                "benefits": plan.benefits,
                "limits": plan.limits,
                "active": plan.active,
            }
            for plan in rows
        ],
        "current_plan": ent["plan_code"],
        "subscription": ent["subscription"],
    }


@router.get("/announcements")
def announcements(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(
        select(Announcement).where(Announcement.active.is_(True)).order_by(Announcement.created_at.desc()).limit(20)
    ).scalars().all()
    return {
        "announcements": [
            {"id": row.id, "title": row.title, "body": row.body,
             "created_at": row.created_at.isoformat() if row.created_at else None}
            for row in rows
        ]
    }


# --------------------------------------------------------------------------- #
# Bookmarks, reports, ratings
# --------------------------------------------------------------------------- #
@router.get("/bookmarks")
def bookmarks(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(
        select(Question).join(Bookmark, Bookmark.question_id == Question.id)
        .where(Bookmark.user_id == user.id)
        .order_by(Bookmark.created_at.desc())
    ).scalars().all()
    return {"questions": [serialize_question(question) for question in rows]}


@router.post("/questions/{question_id}/bookmark", status_code=201)
def add_bookmark(question_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(404, "Question not found")
    ent = entitlements(db, user)
    existing = db.execute(
        select(Bookmark).where(Bookmark.user_id == user.id, Bookmark.question_id == question_id)
    ).scalar_one_or_none()
    if existing:
        return {"bookmarked": True}
    count = db.execute(select(func.count(Bookmark.id)).where(Bookmark.user_id == user.id)).scalar_one()
    limit = int(ent["limits"].get("max_bookmarks", 25))
    if limit >= 0 and count >= limit:
        raise HTTPException(402, f"Bookmark limit reached ({limit}). Upgrade for unlimited bookmarks.")
    db.add(Bookmark(user_id=user.id, question_id=question_id))
    db.commit()
    return {"bookmarked": True}


@router.delete("/questions/{question_id}/bookmark")
def remove_bookmark(question_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.query(Bookmark).filter(Bookmark.user_id == user.id, Bookmark.question_id == question_id).delete()
    db.commit()
    return {"bookmarked": False}


@router.post("/questions/{question_id}/report", status_code=201)
def report_question(question_id: str, payload: ReportIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    if not report_limiter.allow(user.id):
        raise HTTPException(429, "Too many reports. Please try later.")
    if not db.get(Question, question_id):
        raise HTTPException(404, "Question not found")
    report = QuestionReport(question_id=question_id, user_id=user.id, reason=payload.reason, note=payload.note)
    db.add(report)
    db.commit()
    return {"id": report.id, "status": "open"}


@router.post("/questions/{question_id}/difficulty-rating")
def rate_difficulty(question_id: str, payload: RatingIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    if not rating_limiter.allow(user.id):
        raise HTTPException(429, "Too many rating updates. Please slow down.")
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(404, "Question not found")

    answered = db.execute(
        select(func.count(func.distinct(Attempt.id)))
        .join(AttemptAnswer, AttemptAnswer.attempt_id == Attempt.id)
        .where(Attempt.user_id == user.id, AttemptAnswer.question_id == question_id)
    ).scalar_one()
    if not answered:
        raise HTTPException(400, "Answer the question before rating its difficulty")

    rating = db.execute(
        select(DifficultyRating).where(
            DifficultyRating.user_id == user.id, DifficultyRating.question_id == question_id
        )
    ).scalar_one_or_none()
    if rating:
        rating.rating = payload.rating
        rating.attempt_id = payload.attempt_id or rating.attempt_id
    else:
        rating = DifficultyRating(
            user_id=user.id, question_id=question_id, attempt_id=payload.attempt_id, rating=payload.rating
        )
        db.add(rating)
    db.flush()
    refresh_difficulty_snapshot(db, question_id, settings.difficulty_min_sample)
    db.commit()
    return {"rating": payload.rating, "saved": True}


@router.get("/questions/{question_id}/difficulty-summary")
def difficulty_summary(question_id: str, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    snapshot = db.get(DifficultySnapshot, question_id)
    if not snapshot:
        return {"sufficient_sample": False, "rating_count": 0, "message": "No ratings yet"}
    sufficient = snapshot.rating_count >= settings.difficulty_min_sample
    my_rating = db.execute(
        select(DifficultyRating.rating).where(
            DifficultyRating.user_id == user.id, DifficultyRating.question_id == question_id
        )
    ).scalar_one_or_none()
    return {
        "sufficient_sample": sufficient,
        "rating_count": snapshot.rating_count,
        "average_rating": snapshot.average_rating if sufficient else None,
        "distribution": snapshot.rating_distribution if sufficient else None,
        "my_rating": my_rating,
        "message": None if sufficient else "Not enough ratings yet to show an aggregate",
    }


# --------------------------------------------------------------------------- #
# Motivation: leaderboards, streaks, achievements
# --------------------------------------------------------------------------- #
@router.get("/leaderboards")
def leaderboards(period: str = Query("weekly", pattern="^(daily|weekly|monthly|alltime)$"),
                 category: str = Query("overall", pattern="^(overall|tests)$"),
                 limit: int = Query(25, ge=1, le=100),
                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return lb.leaderboard(db, user, period=period, category=category, limit=limit)


@router.get("/leaderboards/me")
def my_leaderboard(period: str = Query("weekly", pattern="^(daily|weekly|monthly|alltime)$"),
                   db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return lb.my_rank(db, user, period=period)


@router.get("/leaderboards/preferences")
def get_preferences(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    pref = lb.preference(db, user)
    db.commit()
    return {"opted_in": pref.opted_in, "display_name": pref.display_name, "hide_name": pref.hide_name}


@router.patch("/leaderboards/preferences")
def set_preferences(payload: LeaderboardPrefIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    pref = lb.preference(db, user)
    pref.opted_in = payload.opted_in
    if payload.display_name is not None:
        pref.display_name = payload.display_name.strip()[:40] or None
    pref.hide_name = not bool(pref.display_name)
    db.commit()
    return {"opted_in": pref.opted_in, "display_name": pref.display_name, "hide_name": pref.hide_name}


@router.get("/streaks/me")
def my_streak(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return streak_summary(db, user)


@router.get("/achievements/me")
def my_achievements(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return achievements_payload(db, user)


# --------------------------------------------------------------------------- #
# Community submissions
# --------------------------------------------------------------------------- #
@router.post("/community-submissions", status_code=201)
def submit_question(payload: SubmissionIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    if not payload.declaration:
        raise HTTPException(400, "You must confirm the originality declaration")
    ent = entitlements(db, user)
    today = local_today(get_timezone(db, user))
    limit = int(ent["limits"].get("community_submissions_per_day", 3))
    used = db.execute(
        select(func.count(CommunitySubmission.id)).where(
            CommunitySubmission.submitted_by == user.id,
            CommunitySubmission.created_at >= datetime.combine(today, datetime.min.time()),
        )
    ).scalar_one()
    if used >= limit:
        raise HTTPException(429, f"Daily submission limit reached ({limit})")

    submission = CommunitySubmission(
        submitted_by=user.id,
        payload=payload.model_dump(),
        declaration_version="v1",
        status="pending",
    )
    db.add(submission)
    db.commit()
    return {"id": submission.id, "status": "pending",
            "message": "Submitted for moderation. It stays private until approved."}


@router.get("/community-submissions/me")
def my_submissions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(
        select(CommunitySubmission).where(CommunitySubmission.submitted_by == user.id)
        .order_by(CommunitySubmission.created_at.desc()).limit(50)
    ).scalars().all()
    return {
        "submissions": [
            {
                "id": row.id,
                "stem": (row.payload or {}).get("stem", "")[:160],
                "status": row.status,
                "review_notes": row.review_notes,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]
    }


@router.get("/attempts")
def list_attempts(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                  limit: int = Query(20, ge=1, le=100)):
    rows = db.execute(
        select(Attempt).where(Attempt.user_id == user.id)
        .order_by(Attempt.created_at.desc()).limit(limit)
    ).scalars().all()
    return {
        "attempts": [
            {
                "id": row.id,
                "title": row.title,
                "kind": row.kind,
                "status": row.status,
                "score": row.score,
                "max_score": row.max_score,
                "correct_count": row.correct_count,
                "incorrect_count": row.incorrect_count,
                "unattempted_count": row.unattempted_count,
                "started_at": row.started_at.isoformat() if row.started_at else None,
                "submitted_at": row.submitted_at.isoformat() if row.submitted_at else None,
            }
            for row in rows
        ]
    }
