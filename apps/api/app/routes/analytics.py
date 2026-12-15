"""Student analytics endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import User
from ..services.analytics import chapter_heatmap, student_overview
from ..services.entitlements import entitlements, require_feature

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    data = student_overview(db, user)
    ent = entitlements(db, user)
    data["analytics_level"] = ent["limits"].get("analytics_level", "basic")
    return data


@router.get("/chapters")
def chapters(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_feature(db, user, "full_analytics")
    return chapter_heatmap(db, user)
