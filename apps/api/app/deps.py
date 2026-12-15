"""FastAPI dependencies: current user / admin resolution and role checks."""
from __future__ import annotations

from typing import List, Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from .database import get_db
from .models import Admin, User
from .security import decode_token


def _bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    token = _bearer(authorization)
    payload = decode_token(token) if token else None
    if not payload or payload.get("kind") != "user":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    user = db.get(User, payload.get("sub"))
    if not user or not user.is_active or user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is not active")
    return user


def get_current_admin(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> Admin:
    token = _bearer(authorization)
    payload = decode_token(token) if token else None
    if not payload or payload.get("kind") != "admin":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Admin authentication required")
    admin = db.get(Admin, payload.get("sub"))
    if not admin or not admin.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin account is not active")
    return admin


def require_roles(*roles: str):
    def checker(admin: Admin = Depends(get_current_admin)) -> Admin:
        if admin.role == "super_admin" or admin.role in roles:
            return admin
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role permissions")

    return checker


CONTENT_ROLES: List[str] = ["content_admin", "subject_expert", "reviewer"]
