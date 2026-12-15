"""Leaderboards: daily / weekly / monthly / all-time with transparent scoring.

Points come from practice and daily activity. Verified test scores are kept in a
separate category so practice XP never masquerades as exam marks.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Attempt,
    LeaderboardEntry,
    LeaderboardPreference,
    User,
    UserDailyActivity,
)
from .entitlements import get_timezone, local_today

CACHE_SECONDS = 300


def period_key(period: str, tz_name: str) -> str:
    today = local_today(tz_name)
    if period == "daily":
        return today.isoformat()
    if period == "weekly":
        year, week, _ = today.isocalendar()
        return f"{year}-W{week:02d}"
    if period == "monthly":
        return today.strftime("%Y-%m")
    return "alltime"


def period_start(period: str, tz_name: str) -> Optional[date]:
    today = local_today(tz_name)
    if period == "daily":
        return today
    if period == "weekly":
        return today - timedelta(days=today.weekday())
    if period == "monthly":
        return today.replace(day=1)
    return None


def _points_for_period(db: Session, period: str, tz_name: str) -> Dict[str, int]:
    start = period_start(period, tz_name)
    query = select(UserDailyActivity.user_id, func.sum(UserDailyActivity.points_earned)).group_by(
        UserDailyActivity.user_id
    )
    if start:
        query = query.where(UserDailyActivity.activity_date >= start)
    return {user_id: int(points or 0) for user_id, points in db.execute(query).all()}


def _test_scores_for_period(db: Session, period: str, tz_name: str) -> Dict[str, float]:
    start = period_start(period, tz_name)
    query = (
        select(Attempt.user_id, func.sum(Attempt.score))
        .where(Attempt.kind == "test", Attempt.status == "submitted")
        .group_by(Attempt.user_id)
    )
    if start:
        query = query.where(Attempt.submitted_at >= datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc))
    return {user_id: float(score or 0) for user_id, score in db.execute(query).all()}


def _display_names(db: Session, user_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    users = db.execute(select(User).where(User.id.in_(user_ids))).scalars().all() if user_ids else []
    prefs = {
        pref.user_id: pref
        for pref in db.execute(
            select(LeaderboardPreference).where(LeaderboardPreference.user_id.in_(user_ids))
        ).scalars().all()
    } if user_ids else {}
    result: Dict[str, Dict[str, Any]] = {}
    for user in users:
        pref = prefs.get(user.id)
        public = bool(pref and pref.opted_in)
        hide = bool(pref and pref.hide_name)
        if public and not hide and pref.display_name:
            name = pref.display_name
        elif public and not hide:
            name = user.first_name or "Learner"
        else:
            name = f"Learner {user.id[-4:].upper()}"
        result[user.id] = {"name": name, "public": public, "avatar": (user.first_name or "L")[:1].upper()}
    return result


def recompute(db: Session, period: str, category: str, tz_name: str) -> List[Dict[str, Any]]:
    key = period_key(period, tz_name)
    if category == "tests":
        scores = _test_scores_for_period(db, period, tz_name)
        rows = [{"user_id": uid, "points": 0, "score": score} for uid, score in scores.items() if score > 0]
    else:
        points = _points_for_period(db, period, tz_name)
        rows = [{"user_id": uid, "points": pts, "score": 0.0} for uid, pts in points.items() if pts > 0]

    rows.sort(key=lambda row: (-row["points"], -row["score"], row["user_id"]))
    db.query(LeaderboardEntry).filter(
        LeaderboardEntry.period_type == period,
        LeaderboardEntry.period_key == key,
        LeaderboardEntry.category == category,
    ).delete(synchronize_session=False)

    snapshot_time = datetime.now(timezone.utc)
    for rank, row in enumerate(rows[:500], start=1):
        db.add(
            LeaderboardEntry(
                user_id=row["user_id"],
                period_type=period,
                period_key=key,
                category=category,
                points=row["points"],
                verified_score=row["score"],
                rank_snapshot=rank,
                calculated_at=snapshot_time,
            )
        )
    db.flush()
    return rows


def _cached(db: Session, period: str, category: str, tz_name: str) -> List[LeaderboardEntry]:
    key = period_key(period, tz_name)
    entries = db.execute(
        select(LeaderboardEntry)
        .where(
            LeaderboardEntry.period_type == period,
            LeaderboardEntry.period_key == key,
            LeaderboardEntry.category == category,
        )
        .order_by(LeaderboardEntry.rank_snapshot)
    ).scalars().all()
    fresh = (
        entries
        and entries[0].calculated_at
        and (datetime.now(timezone.utc) - entries[0].calculated_at.replace(tzinfo=timezone.utc)).total_seconds()
        < CACHE_SECONDS
    )
    if fresh:
        return entries
    recompute(db, period, category, tz_name)
    return db.execute(
        select(LeaderboardEntry)
        .where(
            LeaderboardEntry.period_type == period,
            LeaderboardEntry.period_key == key,
            LeaderboardEntry.category == category,
        )
        .order_by(LeaderboardEntry.rank_snapshot)
    ).scalars().all()


def leaderboard(db: Session, user: User, period: str = "weekly", category: str = "overall",
                limit: int = 25) -> Dict[str, Any]:
    tz_name = get_timezone(db, user)
    entries = _cached(db, period, category, tz_name)
    names = _display_names(db, [entry.user_id for entry in entries[:limit]])
    visible = [
        {
            "rank": entry.rank_snapshot,
            "name": names.get(entry.user_id, {}).get("name", "Learner"),
            "avatar": names.get(entry.user_id, {}).get("avatar", "L"),
            "points": entry.points,
            "verified_score": entry.verified_score,
            "is_me": entry.user_id == user.id,
        }
        for entry in entries[:limit]
    ]
    my_entry = next((entry for entry in entries if entry.user_id == user.id), None)
    return {
        "period": period,
        "category": category,
        "period_key": period_key(period, tz_name),
        "entries": visible,
        "me": (
            {
                "rank": my_entry.rank_snapshot,
                "points": my_entry.points,
                "verified_score": my_entry.verified_score,
                "total_participants": len(entries),
            }
            if my_entry
            else {"rank": None, "points": 0, "verified_score": 0.0, "total_participants": len(entries)}
        ),
    }


def my_rank(db: Session, user: User, period: str = "weekly") -> Dict[str, Any]:
    data = leaderboard(db, user, period=period, category="overall", limit=1)
    return data["me"]


def preference(db: Session, user: User) -> LeaderboardPreference:
    pref = db.get(LeaderboardPreference, user.id)
    if not pref:
        pref = LeaderboardPreference(user_id=user.id, opted_in=False, hide_name=True)
        db.add(pref)
        db.flush()
    return pref
