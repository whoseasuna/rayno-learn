"""Authentication routes: Telegram Mini App, dev login, admin login."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_admin, get_current_user
from ..models import Admin, User
from ..schemas import AdminLoginIn, DevLoginIn, TelegramAuthIn
from ..security import RateLimiter, create_token, validate_telegram_init_data, verify_password
from ..services.entitlements import entitlements
from ..services.users import get_or_create_user, serialize_user

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
admin_router = APIRouter(prefix="/api/v1/admin/auth", tags=["admin-auth"])

login_limiter = RateLimiter(max_events=20, window_seconds=60)


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/telegram")
def telegram_login(payload: TelegramAuthIn, request: Request, db: Session = Depends(get_db)):
    if not login_limiter.allow(f"tg:{_client_key(request)}"):
        raise HTTPException(429, "Too many attempts. Try again shortly.")
    validated = validate_telegram_init_data(payload.init_data)
    if not validated or not validated["user"].get("id"):
        raise HTTPException(401, "Invalid Telegram authentication data")
    tg_user = validated["user"]
    user = get_or_create_user(
        db,
        int(tg_user["id"]),
        first_name=tg_user.get("first_name") or "Student",
        last_name=tg_user.get("last_name"),
        username=tg_user.get("username"),
        language=tg_user.get("language_code") or "en",
    )
    db.commit()
    token = create_token(user.id, kind="user")
    return {
        "token": token,
        "user": serialize_user(user),
        "entitlements": entitlements(db, user),
        "is_admin": bool(user.telegram_id in settings.admin_ids),
    }


@router.post("/dev-login")
def dev_login(payload: DevLoginIn, db: Session = Depends(get_db)):
    if not settings.allow_dev_login:
        raise HTTPException(404, "Not found")
    user = get_or_create_user(db, payload.telegram_id, first_name=payload.first_name)
    db.commit()
    return {
        "token": create_token(user.id, kind="user"),
        "user": serialize_user(user),
        "entitlements": entitlements(db, user),
        "is_admin": bool(user.telegram_id in settings.admin_ids),
    }


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "user": serialize_user(user),
        "entitlements": entitlements(db, user),
        "is_admin": bool(user.telegram_id in settings.admin_ids),
    }


@admin_router.post("/login")
def admin_login(payload: AdminLoginIn, request: Request, db: Session = Depends(get_db)):
    if not login_limiter.allow(f"admin:{_client_key(request)}"):
        raise HTTPException(429, "Too many attempts. Try again shortly.")
    admin = db.execute(select(Admin).where(Admin.email == payload.email.lower().strip())).scalar_one_or_none()
    if not admin or not admin.is_active or not verify_password(payload.password, admin.password_hash):
        raise HTTPException(401, "Invalid email or password")
    admin.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return {
        "token": create_token(admin.id, kind="admin", extra={"role": admin.role}),
        "admin": {"id": admin.id, "email": admin.email, "name": admin.name, "role": admin.role},
    }


@admin_router.get("/me")
def admin_me(admin: Admin = Depends(get_current_admin)):
    return {"id": admin.id, "email": admin.email, "name": admin.name, "role": admin.role}
