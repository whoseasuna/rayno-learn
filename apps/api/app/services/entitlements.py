"""Plan entitlements. Every premium action must call this service server-side."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Attempt, AttemptAnswer, Plan, Subscription, User, UserStreak

DEFAULT_FREE_LIMITS: Dict[str, Any] = {
    "daily_questions": 30,
    "test_access": ["free"],
    "analytics_level": "basic",
    "revision_mode": False,
    "max_bookmarks": 25,
    "community_submissions_per_day": 3,
    "full_mock_tests": False,
}

FULL_LIMITS: Dict[str, Any] = {
    "daily_questions": -1,
    "test_access": ["free", "premium", "pro"],
    "analytics_level": "full",
    "revision_mode": True,
    "max_bookmarks": 5000,
    "community_submissions_per_day": 10,
    "full_mock_tests": True,
}


def get_timezone(db: Session, user: User) -> str:
    streak = db.get(UserStreak, user.id)
    if streak and streak.timezone:
        return streak.timezone
    if user.profile and user.profile.timezone:
        return user.profile.timezone
    return "Asia/Kolkata"


def local_today(tz_name: str) -> "datetime.date":
    try:
        return datetime.now(ZoneInfo(tz_name)).date()
    except Exception:  # invalid tz configured by a user
        return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def local_day_start_utc(tz_name: str, day=None) -> datetime:
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    local_now = datetime.now(tz)
    target = day or local_now.date()
    start_local = datetime(target.year, target.month, target.day, tzinfo=tz)
    return start_local.astimezone(timezone.utc)


def active_subscription(db: Session, user_id: str) -> Optional[Tuple[Subscription, Plan]]:
    now = datetime.now(timezone.utc)
    rows = db.execute(
        select(Subscription, Plan)
        .join(Plan, Plan.id == Subscription.plan_id)
        .where(Subscription.user_id == user_id, Subscription.status.in_(["active", "grace"]))
        .order_by(Subscription.started_at.desc())
    ).all()
    for subscription, plan in rows:
        if subscription.ends_at is None or _ensure_aware(subscription.ends_at) > now:
            return subscription, plan
    return None


def _ensure_aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def current_plan(db: Session, user: User) -> Tuple[str, str, Dict[str, Any], Optional[Subscription]]:
    """Return (plan_code, plan_name, limits, subscription)."""
    found = active_subscription(db, user.id)
    if found:
        subscription, plan = found
        limits = {**DEFAULT_FREE_LIMITS, **(plan.limits or {})}
        return plan.code, plan.name, limits, subscription
    free = db.execute(select(Plan).where(Plan.code == "free")).scalar_one_or_none()
    if free:
        return free.code, free.name, {**DEFAULT_FREE_LIMITS, **(free.limits or {})}, None
    return "free", "Free", dict(DEFAULT_FREE_LIMITS), None


def entitlements(db: Session, user: User) -> Dict[str, Any]:
    code, name, limits, subscription = current_plan(db, user)
    tz = get_timezone(db, user)
    used = questions_used_today(db, user.id, tz)
    return {
        "plan_code": code,
        "plan_name": name,
        "limits": limits,
        "subscription": _subscription_payload(subscription),
        "daily_questions_used": used,
        "daily_questions_limit": limits.get("daily_questions", settings.free_daily_questions),
        "daily_questions_remaining": (
            None
            if int(limits.get("daily_questions", 0)) < 0
            else max(0, int(limits.get("daily_questions", 0)) - used)
        ),
    }


def _subscription_payload(subscription: Optional[Subscription]) -> Optional[Dict[str, Any]]:
    if not subscription:
        return None
    return {
        "id": subscription.id,
        "status": subscription.status,
        "started_at": subscription.started_at.isoformat() if subscription.started_at else None,
        "ends_at": subscription.ends_at.isoformat() if subscription.ends_at else None,
    }


def questions_used_today(db: Session, user_id: str, tz_name: str) -> int:
    start = local_day_start_utc(tz_name)
    total = db.execute(
        select(func.count(AttemptAnswer.id))
        .join(Attempt, Attempt.id == AttemptAnswer.attempt_id)
        .where(Attempt.user_id == user_id, AttemptAnswer.created_at >= start)
    ).scalar_one()
    return int(total or 0)


def require_question_quota(db: Session, user: User, requested: int) -> None:
    from fastapi import HTTPException

    ent = entitlements(db, user)
    limit = ent["daily_questions_limit"]
    if limit is None or int(limit) < 0:
        return
    remaining = max(0, int(limit) - int(ent["daily_questions_used"]))
    if requested > remaining:
        raise HTTPException(
            402,
            (
                f"Daily free limit reached ({limit} questions). "
                f"{remaining} left today — upgrade your plan to continue."
            ),
        )


def require_feature(db: Session, user: User, feature: str) -> None:
    from fastapi import HTTPException

    ent = entitlements(db, user)
    limits = ent["limits"]
    if feature == "revision_mode" and not limits.get("revision_mode"):
        raise HTTPException(402, "Revision mode is available on premium plans.")
    if feature == "full_analytics" and limits.get("analytics_level") != "full":
        raise HTTPException(402, "Detailed analytics are available on premium plans.")
    if feature == "full_mock_tests" and not limits.get("full_mock_tests"):
        raise HTTPException(402, "Full mock tests are available on premium plans.")


def plan_allows_test(limits: Dict[str, Any], plan_code: str) -> bool:
    allowed = limits.get("test_access") or ["free"]
    return plan_code in allowed or int(limits.get("daily_questions", 0)) < 0


def grant_subscription(db: Session, user_id: str, plan: Plan, days: Optional[int] = None,
                       provider_ref: Optional[str] = None) -> Subscription:
    """Grant or extend a subscription (used by manual grants and payment webhooks)."""
    now = datetime.now(timezone.utc)
    existing = active_subscription(db, user_id)
    start = now
    if existing:
        subscription, existing_plan = existing
        if existing_plan.code == plan.code:
            start = _ensure_aware(subscription.ends_at) if subscription.ends_at else now
    duration = days if days is not None else plan.duration_days
    subscription = Subscription(
        user_id=user_id,
        plan_id=plan.id,
        status="active",
        started_at=now,
        ends_at=start + timedelta(days=duration),
        provider_ref=provider_ref,
    )
    db.add(subscription)
    db.flush()
    return subscription
