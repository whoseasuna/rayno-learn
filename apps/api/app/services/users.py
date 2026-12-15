"""User provisioning shared by the API and the Telegram bot."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import StudentProfile, User, UserStreak


def get_or_create_user(
    db: Session,
    telegram_id: int,
    *,
    first_name: str = "Student",
    last_name: Optional[str] = None,
    username: Optional[str] = None,
    language: str = "en",
) -> User:
    user = db.execute(select(User).where(User.telegram_id == telegram_id)).scalar_one_or_none()
    if user:
        user.first_name = first_name or user.first_name
        user.last_name = last_name or user.last_name
        user.username = username or user.username
        user.last_seen_at = datetime.now(timezone.utc)
        return user

    user = User(
        telegram_id=telegram_id,
        first_name=first_name or "Student",
        last_name=last_name,
        username=username,
        language=language,
        last_seen_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()
    db.add(
        StudentProfile(
            user_id=user.id,
            timezone="Asia/Kolkata",
            daily_goal=settings.default_daily_goal,
        )
    )
    db.add(
        UserStreak(
            user_id=user.id,
            timezone="Asia/Kolkata",
            daily_goal=settings.default_daily_goal,
        )
    )
    db.flush()
    return user


def serialize_user(user: User, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = {
        "id": user.id,
        "telegram_id": user.telegram_id,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "timezone": user.profile.timezone if user.profile else "Asia/Kolkata",
        "daily_goal": user.profile.daily_goal if user.profile else settings.default_daily_goal,
        "target_exam_date": (
            user.profile.target_exam_date.isoformat()
            if user.profile and user.profile.target_exam_date
            else None
        ),
    }
    if extra:
        data.update(extra)
    return data
