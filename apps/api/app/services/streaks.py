"""Streaks, daily activity, points and achievement unlocks."""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Achievement, User, UserAchievement, UserDailyActivity, UserStreak
from .entitlements import get_timezone, local_today

DAILY_POINT_CAP = 150
POINTS_PER_TEST = 25
POINTS_PER_CORRECT = 1
POINTS_PER_QUESTION = 1


def get_or_create_streak(db: Session, user: User) -> UserStreak:
    streak = db.get(UserStreak, user.id)
    if streak:
        return streak
    tz = get_timezone(db, user)
    streak = UserStreak(
        user_id=user.id,
        timezone=tz,
        daily_goal=(user.profile.daily_goal if user.profile else 30),
        current_streak=0,
        longest_streak=0,
    )
    db.add(streak)
    db.flush()
    return streak


def _daily_row(db: Session, user_id: str, day) -> UserDailyActivity:
    row = db.execute(
        select(UserDailyActivity).where(
            UserDailyActivity.user_id == user_id, UserDailyActivity.activity_date == day
        )
    ).scalar_one_or_none()
    if row:
        return row
    row = UserDailyActivity(user_id=user_id, activity_date=day)
    db.add(row)
    db.flush()
    return row


def record_activity(
    db: Session,
    user: User,
    *,
    eligible_questions: int = 0,
    correct_questions: int = 0,
    tests_completed: int = 0,
    challenge_completed: bool = False,
) -> Dict[str, Any]:
    streak = get_or_create_streak(db, user)
    tz_name = streak.timezone or get_timezone(db, user)
    today = local_today(tz_name)
    row = _daily_row(db, user.id, today)

    row.eligible_questions += max(0, eligible_questions)
    row.correct_questions += max(0, correct_questions)
    row.tests_completed += max(0, tests_completed)
    if challenge_completed:
        row.challenge_completed = True

    goal = max(5, streak.daily_goal or 30)
    qualifying = row.eligible_questions >= goal or row.tests_completed > 0 or row.challenge_completed
    row.qualifying_activity = qualifying

    points = min(row.eligible_questions, 60) * POINTS_PER_QUESTION
    points += min(row.correct_questions, 60) * POINTS_PER_CORRECT
    points += row.tests_completed * POINTS_PER_TEST
    if row.challenge_completed:
        points += 10
    row.points_earned = min(points, DAILY_POINT_CAP)

    if qualifying and streak.last_qualifying_date != today:
        if streak.last_qualifying_date == today - timedelta(days=1):
            streak.current_streak += 1
        else:
            streak.current_streak = 1
        streak.last_qualifying_date = today
        streak.longest_streak = max(streak.longest_streak, streak.current_streak)

    db.flush()
    return {
        "date": today.isoformat(),
        "eligible_questions": row.eligible_questions,
        "qualifying": qualifying,
        "current_streak": streak.current_streak,
        "longest_streak": streak.longest_streak,
        "points_today": row.points_earned,
        "daily_goal": goal,
    }


def streak_summary(db: Session, user: User) -> Dict[str, Any]:
    streak = get_or_create_streak(db, user)
    today = local_today(streak.timezone)
    row = db.execute(
        select(UserDailyActivity).where(
            UserDailyActivity.user_id == user.id, UserDailyActivity.activity_date == today
        )
    ).scalar_one_or_none()

    # A streak is only "alive" if the last qualifying day is today or yesterday.
    current = streak.current_streak
    if streak.last_qualifying_date and streak.last_qualifying_date < today - timedelta(days=1):
        current = 0

    history = db.execute(
        select(UserDailyActivity.activity_date, UserDailyActivity.qualifying_activity,
               UserDailyActivity.points_earned)
        .where(UserDailyActivity.user_id == user.id)
        .order_by(UserDailyActivity.activity_date.desc())
        .limit(60)
    ).all()

    return {
        "current_streak": current,
        "longest_streak": streak.longest_streak,
        "last_qualifying_date": streak.last_qualifying_date.isoformat() if streak.last_qualifying_date else None,
        "timezone": streak.timezone,
        "daily_goal": max(5, streak.daily_goal or 30),
        "today_questions": row.eligible_questions if row else 0,
        "today_points": row.points_earned if row else 0,
        "today_qualifying": bool(row.qualifying_activity) if row else False,
        "calendar": [
            {
                "date": day.isoformat(),
                "qualifying": bool(qualifying),
                "points": points,
            }
            for day, qualifying, points in history
        ],
    }


def evaluate_achievements(db: Session, user: User) -> List[Dict[str, str]]:
    """Unlock any achievements whose criteria are now met. Returns new unlocks."""
    from ..models import Attempt

    streak = get_or_create_streak(db, user)
    total_answered = db.execute(
        select(Attempt.correct_count + Attempt.incorrect_count)
        .where(Attempt.user_id == user.id, Attempt.status == "submitted")
    ).scalars().all()
    answered = sum(int(value or 0) for value in total_answered)
    submitted = db.execute(
        select(Attempt.id, Attempt.kind, Attempt.score, Attempt.max_score, Attempt.correct_count,
               Attempt.incorrect_count)
        .where(Attempt.user_id == user.id, Attempt.status == "submitted")
    ).all()
    tests_completed = sum(1 for row in submitted if row.kind == "test")
    correct = sum(row.correct_count or 0 for row in submitted)
    attempted = sum((row.correct_count or 0) + (row.incorrect_count or 0) for row in submitted)
    accuracy = (correct / attempted * 100) if attempted >= 20 else 0
    subjects = set()
    for row_id, kind, *_ in submitted:
        pass
    subject_rows = db.execute(
        select(Attempt.subject_id).where(
            Attempt.user_id == user.id, Attempt.status == "submitted", Attempt.subject_id.is_not(None)
        ).distinct()
    ).scalars().all()
    subjects = set(subject_rows)

    stats = {
        "questions_answered": answered,
        "tests_completed": tests_completed,
        "streak": streak.current_streak,
        "accuracy": accuracy,
        "subjects_practiced": len(subjects),
    }

    achievements = db.execute(select(Achievement).where(Achievement.active.is_(True))).scalars().all()
    owned = set(
        db.execute(select(UserAchievement.achievement_id).where(UserAchievement.user_id == user.id)).scalars().all()
    )
    unlocked: List[Dict[str, str]] = []
    for achievement in achievements:
        if achievement.id in owned:
            continue
        criteria = achievement.criteria or {}
        metric = criteria.get("metric")
        target = float(criteria.get("value", 0))
        if not metric or metric not in stats:
            continue
        if metric == "accuracy" and stats["questions_answered"] < int(criteria.get("min_attempts", 20)):
            continue
        if stats[metric] >= target:
            db.add(UserAchievement(user_id=user.id, achievement_id=achievement.id))
            unlocked.append({"code": achievement.code, "title": achievement.title, "icon_key": achievement.icon_key})
    db.flush()
    return unlocked


def achievements_payload(db: Session, user: User) -> Dict[str, Any]:
    rows = db.execute(
        select(Achievement, UserAchievement.unlocked_at)
        .outerjoin(
            UserAchievement,
            (UserAchievement.achievement_id == Achievement.id) & (UserAchievement.user_id == user.id),
        )
        .where(Achievement.active.is_(True))
        .order_by(Achievement.code)
    ).all()
    return {
        "achievements": [
            {
                "code": achievement.code,
                "title": achievement.title,
                "description": achievement.description,
                "icon_key": achievement.icon_key,
                "unlocked": unlocked_at is not None,
                "unlocked_at": unlocked_at.isoformat() if unlocked_at else None,
            }
            for achievement, unlocked_at in rows
        ]
    }
