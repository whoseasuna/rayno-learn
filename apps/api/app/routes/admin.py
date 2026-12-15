"""Admin API: content operations, imports, reviews, tests, plans, analytics, audit."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import CONTENT_ROLES, get_current_admin, require_roles
from ..models import (
    Admin,
    Announcement,
    Attempt,
    AttemptAnswer,
    AuditLog,
    Chapter,
    CommunitySubmission,
    ContentSource,
    DifficultyRating,
    DifficultySnapshot,
    Document,
    ImportJob,
    Plan,
    Question,
    QuestionReport,
    QuestionVersion,
    ReviewItem,
    SourcePermission,
    Subject,
    Subscription,
    Test,
    TestQuestion,
    User,
)
from ..schemas import (
    AnnouncementIn,
    DatasetIngestIn,
    DifficultyReviewIn,
    PlanIn,
    QuestionIn,
    QuestionPatchIn,
    ReviewDecisionIn,
    SourceIn,
    SourcePermissionIn,
    TestIn,
    TestPatch,
)
from ..services import leaderboard as lb
from ..services.ai import engine as ai_engine
from ..services import bulk_ingest
from ..services.analytics import admin_overview, difficulty_insights
from ..services.content import find_duplicate, ingest_pdf
from ..services.entitlements import grant_subscription
from ..services.scoring import refresh_difficulty_snapshot
from ..services.telegram_storage import channel_status, enabled as storage_enabled
from ..services.users import serialize_user

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def audit(db: Session, admin: Admin, action: str, target: Optional[str] = None,
          before: Optional[Dict[str, Any]] = None, after: Optional[Dict[str, Any]] = None) -> None:
    db.add(
        AuditLog(
            actor_id=admin.id,
            actor_type="admin",
            action=action,
            target=target,
            before=before or {},
            after=after or {},
        )
    )


# --------------------------------------------------------------------------- #
# Overview & users
# --------------------------------------------------------------------------- #
@router.get("/overview")
def overview(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    stats = admin_overview(db)
    recent_imports = db.execute(
        select(ImportJob).order_by(ImportJob.created_at.desc()).limit(5)
    ).scalars().all()
    pending = db.execute(
        select(ReviewItem).where(ReviewItem.status == "pending").order_by(ReviewItem.created_at).limit(5)
    ).scalars().all()
    failed = db.execute(
        select(ImportJob).where(ImportJob.status == "failed").order_by(ImportJob.created_at.desc()).limit(5)
    ).scalars().all()
    stats.update(
        {
            "recent_imports": [
                {"id": job.id, "status": job.status, "created_at": job.created_at.isoformat(),
                 "stats": job.stats} for job in recent_imports
            ],
            "pending_review_items": [
                {"id": item.id, "question_id": item.question_id, "reason": item.reason} for item in pending
            ],
            "failed_jobs": [
                {"id": job.id, "error": (job.error_summary or "")[:200]} for job in failed
            ],
            "ai": ai_engine.status(),
            "telegram_storage_enabled": storage_enabled(),
        }
    )
    return stats


@router.get("/users")
def users(search: Optional[str] = None, limit: int = Query(50, ge=1, le=200),          db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    query = select(User).order_by(User.created_at.desc()).limit(limit)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            or_(User.first_name.ilike(pattern), User.username.ilike(pattern),
                User.telegram_id == int(search) if search.strip().lstrip("-").isdigit() else False)
        )
    rows = db.execute(query).scalars().all()
    return {"users": [serialize_user(user) | {"is_active": user.is_active, "is_banned": user.is_banned,
                                              "created_at": user.created_at.isoformat()} for user in rows]}


@router.patch("/users/{user_id}")
def update_user(user_id: str, is_active: bool, db: Session = Depends(get_db),
                admin: Admin = Depends(require_roles("support_admin"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    before = {"is_active": user.is_active}
    user.is_active = is_active
    audit(db, admin, "user.activate" if is_active else "user.suspend", user_id, before, {"is_active": is_active})
    db.commit()
    return {"id": user.id, "is_active": user.is_active}


# --------------------------------------------------------------------------- #
# Syllabus reference data
# --------------------------------------------------------------------------- #
@router.get("/subjects")
def admin_subjects(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    subjects = db.execute(select(Subject).order_by(Subject.order)).scalars().all()
    chapters = db.execute(select(Chapter).order_by(Chapter.order)).scalars().all()
    counts = dict(
        db.execute(
            select(Question.chapter_id, func.count(Question.id))
            .where(Question.status == "approved")
            .group_by(Question.chapter_id)
        ).all()
    )
    return {
        "subjects": [
            {
                "id": subject.id,
                "name": subject.name,
                "chapters": [
                    {"id": chapter.id, "name": chapter.name,
                     "approved_questions": int(counts.get(chapter.id, 0))}
                    for chapter in chapters
                    if chapter.subject_id == subject.id
                ],
            }
            for subject in subjects
        ]
    }


# --------------------------------------------------------------------------- #
# Question bank
# --------------------------------------------------------------------------- #
def _question_admin_payload(question: Question, subject_name: str = "", chapter_name: str = "") -> Dict[str, Any]:
    return {
        "id": question.id,
        "stem": question.stem,
        "subject_id": question.subject_id,
        "subject_name": subject_name,
        "chapter_id": question.chapter_id,
        "chapter_name": chapter_name,
        "difficulty": question.difficulty,
        "question_type": question.question_type,
        "options": question.options,
        "correct_keys": question.correct_keys,
        "explanation": question.explanation,
        "status": question.status,
        "is_ai_generated": question.is_ai_generated,
        "is_demo": question.is_demo,
        "source_title": question.source_title,
        "source_page": question.source_page,
        "version": question.version,
        "provenance": question.provenance,
        "created_at": question.created_at.isoformat() if question.created_at else None,
    }


@router.get("/questions")
def list_questions(status: Optional[str] = None, subject_id: Optional[str] = None,
                   search: Optional[str] = None, page: int = Query(1, ge=1),
                   page_size: int = Query(25, ge=1, le=100),
                   db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    query = select(Question)
    if status:
        query = query.where(Question.status == status)
    if subject_id:
        query = query.where(Question.subject_id == subject_id)
    if search:
        query = query.where(Question.stem.ilike(f"%{search.strip()}%"))
    total = db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    rows = db.execute(
        query.order_by(Question.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    subjects = {s.id: s.name for s in db.execute(select(Subject)).scalars().all()}
    chapters = {c.id: c.name for c in db.execute(select(Chapter)).scalars().all()}
    return {
        "total": total,
        "page": page,
        "items": [
            _question_admin_payload(q, subjects.get(q.subject_id, ""), chapters.get(q.chapter_id or "", ""))
            for q in rows
        ],
    }


@router.post("/questions", status_code=201)
def create_question(payload: QuestionIn, db: Session = Depends(get_db),
                    admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    if not db.get(Subject, payload.subject_id):
        raise HTTPException(400, "Unknown subject")
    keys = {option.get("key", "").upper() for option in payload.options}
    if not set(key.upper() for key in payload.correct_keys).issubset(keys):
        raise HTTPException(400, "Correct answer must match one of the options")
    duplicate = find_duplicate(db, payload.stem, subject_id=payload.subject_id)
    question = Question(
        subject_id=payload.subject_id,
        chapter_id=payload.chapter_id,
        topic_id=payload.topic_id,
        stem=payload.stem,
        question_type=payload.question_type,
        difficulty=payload.difficulty,
        options=payload.options,
        correct_keys=[k.upper() for k in payload.correct_keys],
        explanation=payload.explanation,
        status=payload.status if payload.status in {"draft", "approved"} else "draft",
        source_id=payload.source_id,
        source_title=payload.source_title,
        source_page=payload.source_page,
        source_question_no=payload.source_question_no,
        provenance={"created_by": "admin", "admin_id": admin.id},
        created_by=admin.id,
    )
    db.add(question)
    db.flush()
    if question.status == "draft" or duplicate:
        db.add(
            ReviewItem(
                question_id=question.id,
                reason="possible_duplicate" if duplicate else "awaiting_verification",
            )
        )
    audit(db, admin, "question.create", question.id, {}, {"stem": question.stem[:120], "status": question.status})
    db.commit()
    return {
        "question": _question_admin_payload(question),
        "duplicate_warning": (
            {"question_id": duplicate[0].id, "similarity": round(duplicate[1], 3)} if duplicate else None
        ),
    }


@router.patch("/questions/{question_id}")
def update_question(question_id: str, payload: QuestionPatchIn, db: Session = Depends(get_db),
                    admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(404, "Question not found")
    before = {
        "stem": question.stem, "options": question.options, "correct_keys": question.correct_keys,
        "difficulty": question.difficulty, "status": question.status, "version": question.version,
    }
    db.add(
        QuestionVersion(
            question_id=question.id,
            version=question.version,
            snapshot=before,
            changed_by=admin.id,
            change_reason=payload.change_reason,
        )
    )
    updates = payload.model_dump(exclude_unset=True, exclude={"change_reason"})
    if "options" in updates and updates["options"]:
        keys = {option.get("key", "").upper() for option in updates["options"]}
        target_keys = {k.upper() for k in (updates.get("correct_keys") or question.correct_keys)}
        if not target_keys.issubset(keys):
            raise HTTPException(400, "Correct answer must match one of the options")
    for field, value in updates.items():
        if field == "correct_keys" and value:
            value = [str(key).upper() for key in value]
        setattr(question, field, value)
    question.version += 1
    if question.status == "approved" and "status" not in updates:
        question.status = "draft"
        db.add(ReviewItem(question_id=question.id, reason="edited_after_approval"))
    audit(db, admin, "question.update", question.id, before, updates)
    db.commit()
    return {"question": _question_admin_payload(question)}


@router.post("/questions/{question_id}/archive")
def archive_question(question_id: str, db: Session = Depends(get_db),
                     admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(404, "Question not found")
    question.status = "archived"
    question.archived_at = datetime.now(timezone.utc)
    audit(db, admin, "question.archive", question.id, {}, {"status": "archived"})
    db.commit()
    return {"id": question.id, "status": question.status}


@router.post("/questions/{question_id}/restrict")
def restrict_question(question_id: str, reason: str = "rights_or_quality_concern",
                      db: Session = Depends(get_db), admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(404, "Question not found")
    question.status = "restricted"
    audit(db, admin, "question.restrict", question.id, {}, {"reason": reason})
    db.commit()
    return {"id": question.id, "status": question.status}


# --------------------------------------------------------------------------- #
# Review queue
# --------------------------------------------------------------------------- #
@router.get("/review-queue")
def review_queue(status: str = "pending", db: Session = Depends(get_db),
                 admin: Admin = Depends(get_current_admin)):
    rows = db.execute(
        select(ReviewItem, Question)
        .join(Question, Question.id == ReviewItem.question_id)
        .where(ReviewItem.status == status)
        .order_by(ReviewItem.created_at)
        .limit(100)
    ).all()
    subjects = {s.id: s.name for s in db.execute(select(Subject)).scalars().all()}
    chapters = {c.id: c.name for c in db.execute(select(Chapter)).scalars().all()}
    return {
        "items": [
            {
                "id": item.id,
                "reason": item.reason,
                "status": item.status,
                "created_at": item.created_at.isoformat() if item.created_at else None,
                "question": _question_admin_payload(
                    question, subjects.get(question.subject_id, ""), chapters.get(question.chapter_id or "", "")
                ),
            }
            for item, question in rows
        ]
    }


@router.post("/reviews/{review_id}/approve")
def approve_review(review_id: str, payload: ReviewDecisionIn, db: Session = Depends(get_db),
                   admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    item = db.get(ReviewItem, review_id)
    if not item:
        raise HTTPException(404, "Review item not found")
    question = db.get(Question, item.question_id)
    if not question:
        raise HTTPException(404, "Question not found")
    if not question.correct_keys or len(question.options or []) < 2:
        raise HTTPException(400, "Question needs options and a verified answer before approval")
    item.status = "approved"
    item.reviewer_id = admin.id
    item.notes = payload.notes
    item.reviewed_at = datetime.now(timezone.utc)
    question.status = "approved"
    question.published_at = datetime.now(timezone.utc)
    audit(db, admin, "review.approve", question.id, {"status": "draft"}, {"status": "approved"})
    db.commit()
    return {"id": item.id, "status": item.status, "question_status": question.status}


@router.post("/reviews/{review_id}/reject")
def reject_review(review_id: str, payload: ReviewDecisionIn, db: Session = Depends(get_db),
                  admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    item = db.get(ReviewItem, review_id)
    if not item:
        raise HTTPException(404, "Review item not found")
    item.status = "rejected"
    item.reviewer_id = admin.id
    item.notes = payload.notes
    item.reviewed_at = datetime.now(timezone.utc)
    question = db.get(Question, item.question_id)
    if question:
        question.status = "rejected"
        audit(db, admin, "review.reject", question.id, {}, {"notes": payload.notes})
    db.commit()
    return {"id": item.id, "status": item.status}


# --------------------------------------------------------------------------- #
# Sources & imports
# --------------------------------------------------------------------------- #
@router.get("/sources")
def list_sources(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    rows = db.execute(select(ContentSource).order_by(ContentSource.created_at.desc())).scalars().all()
    return {
        "sources": [
            {
                "id": source.id, "name": source.name, "owner": source.owner, "url": source.url,
                "source_type": source.source_type, "license_id": source.license_id,
                "permission_status": source.permission_status,
                "permitted_actions": source.permitted_actions, "attribution": source.attribution,
                "evidence_ref": source.evidence_ref, "is_demo": source.is_demo,
                "checked_at": source.checked_at.isoformat() if source.checked_at else None,
                "notes": source.notes,
            }
            for source in rows
        ]
    }


@router.post("/sources", status_code=201)
def create_source(payload: SourceIn, db: Session = Depends(get_db),
                  admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    if payload.permission_status not in {"pending", "approved", "licensed", "restricted", "blocked", "expired"}:
        raise HTTPException(400, "Invalid permission status")
    source = ContentSource(**payload.model_dump(), checked_at=datetime.now(timezone.utc))
    db.add(source)
    audit(db, admin, "source.create", payload.name, {}, payload.model_dump())
    db.commit()
    return {"id": source.id}


@router.patch("/sources/{source_id}/permissions")
def update_source_permissions(source_id: str, payload: SourcePermissionIn, db: Session = Depends(get_db),
                              admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    source = db.get(ContentSource, source_id)
    if not source:
        raise HTTPException(404, "Source not found")
    before = {"permission_status": source.permission_status, "permitted_actions": source.permitted_actions}
    source.permission_status = payload.permission_status
    source.permitted_actions = payload.permitted_actions
    source.evidence_ref = payload.evidence_ref or source.evidence_ref
    source.notes = payload.notes or source.notes
    source.checked_at = datetime.now(timezone.utc)
    for action in payload.permitted_actions:
        db.add(
            SourcePermission(
                source_id=source.id, permitted_action=action, allowed=True,
                conditions=None, attribution_text=source.attribution,
            )
        )
    audit(db, admin, "source.permissions", source.id, before, payload.model_dump())
    db.commit()
    return {"id": source.id, "permission_status": source.permission_status}


@router.post("/imports/pdf", status_code=201)
async def import_pdf(
    file: UploadFile = File(...),
    source_id: str = Form(...),
    subject_id: str = Form(...),
    chapter_id: Optional[str] = Form(None),
    auto_publish: bool = Form(False),
    store_in_telegram: bool = Form(True),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_roles(*CONTENT_ROLES)),
):
    source = db.get(ContentSource, source_id)
    if not source:
        raise HTTPException(404, "Source not found")
    if not file.filename or not file.filename.lower().endswith((".pdf", ".docx", ".txt")):
        raise HTTPException(400, "Only PDF (or plain text) imports are supported")
    data = await file.read()
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "File exceeds the 25 MB limit")
    if file.filename.lower().endswith((".docx", ".txt")):
        raise HTTPException(400, "This build extracts PDFs. Convert DOCX/TXT to PDF first.")

    telegram_ref = None
    telegram_file_id = None
    telegram_message_id = None
    telegram_channel = None
    if store_in_telegram and storage_enabled():
        from ..services.telegram_storage import upload_document

        try:
            stored = await upload_document(data, file.filename, caption=f"Rayno Learn import: {file.filename}")
            telegram_file_id = stored.get("file_id")
            telegram_message_id = stored.get("message_id")
            telegram_channel = stored.get("channel_id")
            telegram_ref = f"tg:{telegram_channel}:{telegram_message_id}:{telegram_file_id}"
        except Exception as exc:  # storage failure must not block the import
            telegram_ref = f"storage-error:{exc}"

    try:
        result = ingest_pdf(
            db,
            filename=file.filename,
            data=data,
            source_id=source_id,
            created_by=admin.id,
            auto_publish=auto_publish,
            storage_ref=telegram_ref,
            telegram_file_id=telegram_file_id,
            telegram_message_id=telegram_message_id,
            telegram_channel_id=telegram_channel,
            subject_id=subject_id,
            chapter_id=chapter_id,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    audit(db, admin, "import.pdf", result["job_id"], {}, result["stats"])
    db.commit()
    return result


@router.get("/imports")
def list_imports(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    rows = db.execute(select(ImportJob).order_by(ImportJob.created_at.desc()).limit(100)).scalars().all()
    documents = {doc.id: doc for doc in db.execute(select(Document)).scalars().all()}
    return {
        "imports": [
            {
                "id": job.id,
                "status": job.status,
                "stats": job.stats,
                "error_summary": job.error_summary,
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "completed_at": job.completed_at.isoformat() if job.completed_at else None,
                "document": (
                    {
                        "id": documents[job.document_id].id,
                        "filename": documents[job.document_id].filename,
                        "page_count": documents[job.document_id].page_count,
                        "sha256": documents[job.document_id].sha256,
                        "telegram_file_id": documents[job.document_id].telegram_file_id,
                        "status": documents[job.document_id].status,
                    }
                    if job.document_id and job.document_id in documents
                    else None
                ),
            }
            for job in rows
        ]
    }


@router.post("/imports/{job_id}/process")
async def process_import(
    job_id: str,
    source_id: str,
    subject_id: str,
    chapter_id: Optional[str] = None,
    auto_publish: bool = False,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_roles(*CONTENT_ROLES)),
):
    """Run extraction for a document uploaded through the Telegram bot."""
    job = db.get(ImportJob, job_id)
    if not job or not job.document_id:
        raise HTTPException(404, "Import job not found")
    document = db.get(Document, job.document_id)
    if not document:
        raise HTTPException(404, "Document not found")
    source = db.get(ContentSource, source_id)
    if not source:
        raise HTTPException(404, "Source not found")
    if source.permission_status not in {"approved", "licensed"}:
        raise HTTPException(400, "Record permission evidence for this source before importing")
    if not document.telegram_file_id:
        raise HTTPException(400, "Document has no Telegram file reference to retrieve")

    from ..services.telegram_storage import get_file_bytes

    try:
        data = await get_file_bytes(document.telegram_file_id)
    except Exception as exc:
        job.status = "failed"
        job.error_summary = f"Telegram retrieval failed: {exc}"
        db.commit()
        raise HTTPException(502, f"Could not retrieve the document from Telegram: {exc}")

    job.status = "running"
    job.attempts += 1
    db.commit()
    try:
        result = ingest_pdf(
            db,
            filename=document.filename,
            data=data,
            source_id=source_id,
            created_by=admin.id,
            auto_publish=auto_publish,
            storage_ref=document.storage_ref,
            telegram_file_id=document.telegram_file_id,
            telegram_message_id=document.telegram_message_id,
            telegram_channel_id=document.telegram_channel_id,
            subject_id=subject_id,
            chapter_id=chapter_id,
            document=document,
        )
        job.status = "completed"
        job.stats = {**(job.stats or {}), **result["stats"], "linked_job": result["job_id"]}
        job.completed_at = datetime.now(timezone.utc)
        audit(db, admin, "import.process", job.id, {}, result["stats"])
        db.commit()
        return {"job_id": job.id, "result_job_id": result["job_id"], **result}
    except ValueError as exc:
        db.rollback()
        job = db.get(ImportJob, job_id)
        if job:
            job.status = "failed"
            job.error_summary = str(exc)
            db.commit()
        raise HTTPException(400, str(exc))


# --------------------------------------------------------------------------- #
# Dataset ingestion (fills the bank from open sources)
# --------------------------------------------------------------------------- #
@router.get("/ingest/status")
def ingest_status(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    status = bulk_ingest.bank_status(db)
    return {
        **status,
        "dataset": {"name": bulk_ingest.MMLU_DATASET, "license": bulk_ingest.MMLU_LICENSE,
                    "homepage": bulk_ingest.MMLU_HOMEPAGE},
        "presets": {name: configs for name, configs in bulk_ingest.MMLU_PRESETS.items()},
        "supported_configs": list(bulk_ingest.MMLU_CONFIG_SUBJECTS),
    }


@router.post("/ingest/mmlu")
def ingest_mmlu_start(
    payload: DatasetIngestIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_roles(*CONTENT_ROLES)),
):
    """Start a dataset import. Runs in the background; poll /ingest/status."""
    selected = payload.configs or list(bulk_ingest.MMLU_PRESETS.get(payload.preset, []))
    if not selected:
        raise HTTPException(400, f"Unknown preset '{payload.preset}'")
    unknown = [name for name in selected if name not in bulk_ingest.MMLU_CONFIG_SUBJECTS]
    if unknown:
        raise HTTPException(400, f"Unsupported dataset config(s): {', '.join(unknown)}")
    started = bulk_ingest.run_in_background(
        configs=payload.configs,
        preset=payload.preset,
        limit_per_config=payload.limit_per_config,
        status=payload.status,
        created_by=admin.id,
    )
    audit(db, admin, "ingest.mmlu", payload.preset, {}, payload.model_dump())
    db.commit()
    if not started:
        return {"started": False, "detail": "An import is already running"}
    return {
        "started": True,
        "detail": "Import running in the background. Poll /api/v1/admin/ingest/status for counts.",
        "preset": payload.preset,
        "limit_per_config": payload.limit_per_config,
    }


@router.post("/ingest/topup")
def ingest_topup(db: Session = Depends(get_db), admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    """Fill the approved bank up to AUTO_INGEST_TARGET if it is short."""
    started = bulk_ingest.top_up(settings.auto_ingest_target, created_by=admin.id)
    audit(db, admin, "ingest.topup", str(settings.auto_ingest_target), {}, {"started": started})
    db.commit()
    return {"started": started, "target": settings.auto_ingest_target}


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #
@router.get("/tests")
def admin_tests(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    rows = db.execute(select(Test).order_by(Test.created_at.desc())).scalars().all()
    counts = dict(
        db.execute(select(TestQuestion.test_id, func.count(TestQuestion.id)).group_by(TestQuestion.test_id)).all()
    )
    attempts = dict(
        db.execute(
            select(Attempt.test_id, func.count(Attempt.id)).where(Attempt.status == "submitted")
            .group_by(Attempt.test_id)
        ).all()
    )
    return {
        "tests": [
            {
                "id": test.id, "title": test.title, "test_type": test.test_type,
                "duration_minutes": test.duration_minutes, "status": test.status,
                "question_count": int(counts.get(test.id, 0)),
                "attempts": int(attempts.get(test.id, 0)),
                "plan_code": test.plan_code, "correct_marks": test.correct_marks,
                "negative_marks": test.negative_marks, "publish_results": test.publish_results,
                "release_solutions": test.release_solutions,
                "availability_start": test.availability_start.isoformat() if test.availability_start else None,
                "availability_end": test.availability_end.isoformat() if test.availability_end else None,
            }
            for test in rows
        ]
    }


@router.post("/tests", status_code=201)
def create_test(payload: TestIn, db: Session = Depends(get_db),
                admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    payload_data = payload.model_dump(exclude={"question_ids"})
    test = Test(**payload_data)
    db.add(test)
    db.flush()
    for position, question_id in enumerate(payload.question_ids):
        if db.get(Question, question_id):
            db.add(TestQuestion(test_id=test.id, question_id=question_id, position=position))
    audit(db, admin, "test.create", test.id, {}, {"title": test.title, "status": test.status})
    db.commit()
    return {"id": test.id}


@router.patch("/tests/{test_id}")
def update_test(test_id: str, payload: TestPatch, db: Session = Depends(get_db),
                admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    test = db.get(Test, test_id)
    if not test:
        raise HTTPException(404, "Test not found")
    data = payload.model_dump(exclude_unset=True)
    question_ids = data.pop("question_ids", None)
    before = {field: getattr(test, field, None) for field in data}
    for field, value in data.items():
        setattr(test, field, value)
    if question_ids is not None:
        if not question_ids:
            raise HTTPException(400, "A test needs at least one question")
        db.query(TestQuestion).filter(TestQuestion.test_id == test.id).delete()
        for position, question_id in enumerate(question_ids):
            if db.get(Question, question_id):
                db.add(TestQuestion(test_id=test.id, question_id=question_id, position=position))
    audit(db, admin, "test.update", test.id, before, data)
    db.commit()
    return {"id": test.id, "status": test.status}


@router.post("/tests/{test_id}/publish")
def publish_test(test_id: str, db: Session = Depends(get_db),
                 admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    test = db.get(Test, test_id)
    if not test:
        raise HTTPException(404, "Test not found")
    count = db.execute(select(func.count(TestQuestion.id)).where(TestQuestion.test_id == test.id)).scalar_one()
    if count == 0:
        raise HTTPException(400, "Add questions before publishing")
    test.status = "published"
    audit(db, admin, "test.publish", test.id, {}, {"status": "published"})
    db.commit()
    return {"id": test.id, "status": test.status}


# --------------------------------------------------------------------------- #
# Plans & subscriptions
# --------------------------------------------------------------------------- #
@router.get("/plans")
def admin_plans(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    rows = db.execute(select(Plan).order_by(Plan.sort_order)).scalars().all()
    subs = dict(
        db.execute(
            select(Subscription.plan_id, func.count(Subscription.id))
            .where(Subscription.status == "active")
            .group_by(Subscription.plan_id)
        ).all()
    )
    return {
        "plans": [
            {
                "id": plan.id, "code": plan.code, "name": plan.name, "price_cents": plan.price_cents,
                "currency": plan.currency, "duration_days": plan.duration_days,
                "benefits": plan.benefits, "limits": plan.limits, "active": plan.active,
                "sort_order": plan.sort_order, "active_subscriptions": int(subs.get(plan.id, 0)),
            }
            for plan in rows
        ]
    }


@router.post("/plans", status_code=201)
def create_plan(payload: PlanIn, db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    if db.execute(select(Plan).where(Plan.code == payload.code)).scalar_one_or_none():
        raise HTTPException(409, "A plan with this code already exists")
    plan = Plan(**payload.model_dump())
    db.add(plan)
    audit(db, admin, "plan.create", plan.code, {}, payload.model_dump())
    db.commit()
    return {"id": plan.id}


@router.patch("/plans/{plan_id}")
def update_plan(plan_id: str, payload: PlanIn, db: Session = Depends(get_db),
                admin: Admin = Depends(get_current_admin)):
    plan = db.get(Plan, plan_id)
    if not plan:
        raise HTTPException(404, "Plan not found")
    for field, value in payload.model_dump().items():
        setattr(plan, field, value)
    audit(db, admin, "plan.update", plan.id, {}, payload.model_dump())
    db.commit()
    return {"id": plan.id}


@router.get("/subscriptions")
def list_subscriptions(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    rows = db.execute(
        select(Subscription, Plan, User)
        .join(Plan, Plan.id == Subscription.plan_id)
        .join(User, User.id == Subscription.user_id)
        .order_by(Subscription.created_at.desc()).limit(200)
    ).all()
    return {
        "subscriptions": [
            {
                "id": sub.id,
                "user": {"id": user.id, "name": user.first_name, "telegram_id": user.telegram_id},
                "plan": plan.name,
                "status": sub.status,
                "started_at": sub.started_at.isoformat() if sub.started_at else None,
                "ends_at": sub.ends_at.isoformat() if sub.ends_at else None,
                "provider_ref": sub.provider_ref,
            }
            for sub, plan, user in rows
        ]
    }


@router.post("/subscriptions/grant", status_code=201)
def grant_manual(user_id: str, plan_code: str, days: Optional[int] = None,
                 db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    plan = db.execute(select(Plan).where(Plan.code == plan_code)).scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "Plan not found")
    subscription = grant_subscription(db, user.id, plan, days=days, provider_ref=f"manual:{admin.id}")
    audit(db, admin, "subscription.grant", user.id, {}, {"plan": plan.code, "days": days})
    db.commit()
    return {"id": subscription.id, "ends_at": subscription.ends_at.isoformat()}


# --------------------------------------------------------------------------- #
# AI studio
# --------------------------------------------------------------------------- #
@router.get("/ai/status")
def ai_status(admin: Admin = Depends(get_current_admin)):
    return ai_engine.status()


@router.post("/ai/generate", status_code=201)
async def ai_generate(subject_id: str, chapter_id: str, count: int = Query(5, ge=1, le=20),
                      difficulty: str = Query("medium", pattern="^(easy|medium|hard)$"),
                      db: Session = Depends(get_db),
                      admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    subject = db.get(Subject, subject_id)
    chapter = db.get(Chapter, chapter_id)
    if not subject or not chapter:
        raise HTTPException(400, "Unknown subject or chapter")
    try:
        items = await ai_engine.generate_questions(
            subject=subject.name, chapter=chapter.name, topic=chapter.name, difficulty=difficulty, count=count
        )
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"AI provider error: {exc}")

    created = []
    for item in items:
        duplicate = find_duplicate(db, item["stem"], subject_id=subject_id)
        if duplicate:
            continue
        question = Question(
            subject_id=subject_id,
            chapter_id=chapter_id,
            stem=item["stem"],
            difficulty=item["difficulty"],
            options=item["options"],
            correct_keys=item["correct_keys"],
            explanation=item["explanation"],
            status="draft",
            is_ai_generated=True,
            provenance={"created_by": "ai", "admin_id": admin.id, "provider": ai_engine.provider,
                        "model": ai_engine.model, "verified": False},
            created_by=admin.id,
        )
        db.add(question)
        db.flush()
        db.add(ReviewItem(question_id=question.id, reason="ai_generated_unverified"))
        created.append(question.id)
    audit(db, admin, "ai.generate", chapter_id, {}, {"created": len(created), "requested": count})
    db.commit()
    return {"created": created, "count": len(created)}


# --------------------------------------------------------------------------- #
# Community submissions & reports
# --------------------------------------------------------------------------- #
@router.get("/community-submissions")
def community_queue(status: str = "pending", db: Session = Depends(get_db),
                    admin: Admin = Depends(get_current_admin)):
    rows = db.execute(
        select(CommunitySubmission, User)
        .join(User, User.id == CommunitySubmission.submitted_by)
        .where(CommunitySubmission.status == status)
        .order_by(CommunitySubmission.created_at)
        .limit(100)
    ).all()
    return {
        "submissions": [
            {
                "id": submission.id,
                "status": submission.status,
                "payload": submission.payload,
                "declaration_version": submission.declaration_version,
                "submitter": {"id": user.id, "name": user.first_name},
                "created_at": submission.created_at.isoformat() if submission.created_at else None,
            }
            for submission, user in rows
        ]
    }


@router.post("/community-submissions/{submission_id}/approve")
def approve_submission(submission_id: str, payload: ReviewDecisionIn, db: Session = Depends(get_db),
                       admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    submission = db.get(CommunitySubmission, submission_id)
    if not submission:
        raise HTTPException(404, "Submission not found")
    if submission.status != "pending":
        raise HTTPException(409, "Submission already reviewed")
    data = submission.payload or {}
    subject_id = data.get("subject_id")
    if not subject_id or not db.get(Subject, subject_id):
        raise HTTPException(400, "Submission has an invalid subject")
    question = Question(
        subject_id=subject_id,
        chapter_id=data.get("chapter_id"),
        stem=data.get("stem", ""),
        options=data.get("options", []),
        correct_keys=data.get("correct_keys", []),
        explanation=data.get("explanation"),
        status="approved",
        source_title="Community submission",
        provenance={"created_by": "student", "submission_id": submission.id,
                    "declaration_version": submission.declaration_version},
        published_at=datetime.now(timezone.utc),
        created_by=admin.id,
    )
    db.add(question)
    db.flush()
    submission.status = "approved"
    submission.reviewer_id = admin.id
    submission.review_notes = payload.notes
    submission.reviewed_at = datetime.now(timezone.utc)
    submission.published_question_id = question.id
    audit(db, admin, "submission.approve", submission.id, {}, {"question_id": question.id})
    db.commit()
    return {"id": submission.id, "question_id": question.id}


@router.post("/community-submissions/{submission_id}/reject")
def reject_submission(submission_id: str, payload: ReviewDecisionIn, db: Session = Depends(get_db),
                      admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    submission = db.get(CommunitySubmission, submission_id)
    if not submission:
        raise HTTPException(404, "Submission not found")
    submission.status = "rejected"
    submission.reviewer_id = admin.id
    submission.review_notes = payload.notes
    submission.reviewed_at = datetime.now(timezone.utc)
    audit(db, admin, "submission.reject", submission.id, {}, {"notes": payload.notes})
    db.commit()
    return {"id": submission.id, "status": submission.status}


@router.get("/reports")
def list_reports(status: str = "open", db: Session = Depends(get_db),
                 admin: Admin = Depends(get_current_admin)):
    rows = db.execute(
        select(QuestionReport, Question)
        .join(Question, Question.id == QuestionReport.question_id)
        .where(QuestionReport.status == status)
        .order_by(QuestionReport.created_at.desc()).limit(100)
    ).all()
    return {
        "reports": [
            {
                "id": report.id, "question_id": question.id, "stem": question.stem[:160],
                "reason": report.reason, "note": report.note,
                "created_at": report.created_at.isoformat() if report.created_at else None,
            }
            for report, question in rows
        ]
    }


@router.post("/reports/{report_id}/resolve")
def resolve_report(report_id: str, db: Session = Depends(get_db),
                   admin: Admin = Depends(require_roles(*CONTENT_ROLES))):
    report = db.get(QuestionReport, report_id)
    if not report:
        raise HTTPException(404, "Report not found")
    report.status = "resolved"
    audit(db, admin, "report.resolve", report.id, {}, {"status": "resolved"})
    db.commit()
    return {"id": report.id, "status": report.status}


# --------------------------------------------------------------------------- #
# Difficulty intelligence
# --------------------------------------------------------------------------- #
@router.get("/question-difficulty-insights")
def question_difficulty(limit: int = Query(100, ge=1, le=300), db: Session = Depends(get_db),
                        admin: Admin = Depends(get_current_admin)):
    return {"insights": difficulty_insights(db, limit=limit)}


@router.post("/questions/{question_id}/difficulty-review")
def difficulty_review(question_id: str, payload: DifficultyReviewIn, db: Session = Depends(get_db),
                      admin: Admin = Depends(require_roles("reviewer", "subject_expert", "content_admin"))):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(404, "Question not found")
    before = {"difficulty": question.difficulty, "version": question.version}
    if payload.decision == "accept":
        if not payload.difficulty:
            raise HTTPException(400, "Provide the accepted difficulty")
        db.add(
            QuestionVersion(question_id=question.id, version=question.version, snapshot=before,
                            changed_by=admin.id, change_reason=payload.reason or "difficulty review")
        )
        question.difficulty = payload.difficulty
        question.version += 1
    elif payload.decision == "more_review":
        db.add(ReviewItem(question_id=question.id, reason="difficulty_needs_more_review"))
    audit(db, admin, f"difficulty.{payload.decision}", question.id, before,
          {"difficulty": question.difficulty, "reason": payload.reason})
    db.commit()
    return {"id": question.id, "difficulty": question.difficulty, "decision": payload.decision}


# --------------------------------------------------------------------------- #
# Storage, analytics, announcements, system & audit
# --------------------------------------------------------------------------- #
@router.get("/storage")
async def storage(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    total_documents = db.execute(select(func.count(Document.id))).scalar_one()
    total_bytes = db.execute(select(func.coalesce(func.sum(Document.size_bytes), 0))).scalar_one()
    recent = db.execute(select(Document).order_by(Document.created_at.desc()).limit(50)).scalars().all()
    return {
        "enabled": storage_enabled(),
        "channel": await channel_status(),
        "document_count": total_documents,
        "total_bytes": int(total_bytes or 0),
        "documents": [
            {
                "id": doc.id, "filename": doc.filename, "size_bytes": doc.size_bytes,
                "page_count": doc.page_count, "status": doc.status,
                "telegram_file_id": doc.telegram_file_id,
                "telegram_message_id": doc.telegram_message_id,
                "sha256": doc.sha256,
                "created_at": doc.created_at.isoformat() if doc.created_at else None,
            }
            for doc in recent
        ],
    }


@router.get("/analytics")
def admin_analytics(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    attempts = db.execute(select(func.count(Attempt.id)).where(Attempt.status == "submitted")).scalar_one()
    avg_score = db.execute(
        select(func.avg(Attempt.score)).where(Attempt.status == "submitted", Attempt.kind == "test")
    ).scalar_one()
    top_questions = db.execute(
        select(Question.stem, func.count(AttemptAnswer.id))
        .join(AttemptAnswer, AttemptAnswer.question_id == Question.id)
        .group_by(Question.id)
        .order_by(func.count(AttemptAnswer.id).desc())
        .limit(10)
    ).all()
    active_subs = db.execute(
        select(func.count(Subscription.id)).where(Subscription.status == "active")
    ).scalar_one()
    by_subject = db.execute(
        select(Subject.name, func.count(Question.id))
        .join(Question, Question.subject_id == Subject.id)
        .where(Question.status == "approved")
        .group_by(Subject.id)
    ).all()
    sample_user = db.execute(select(User).limit(1)).scalars().first()
    leaderboard_preview = (
        lb.leaderboard(db, sample_user, period="weekly", category="overall", limit=5)["entries"]
        if sample_user
        else []
    )
    return {
        "attempts": attempts,
        "average_test_score": round(float(avg_score or 0), 2),
        "active_subscriptions": active_subs,
        "questions_by_subject": [{"subject": name, "count": int(count)} for name, count in by_subject],
        "most_attempted": [{"stem": stem[:140], "attempts": int(count)} for stem, count in top_questions],
        "leaderboard_snapshot": leaderboard_preview,
    }


@router.get("/announcements")
def admin_announcements(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    rows = db.execute(select(Announcement).order_by(Announcement.created_at.desc())).scalars().all()
    return {
        "announcements": [
            {"id": row.id, "title": row.title, "body": row.body, "active": row.active,
             "created_at": row.created_at.isoformat() if row.created_at else None}
            for row in rows
        ]
    }


@router.post("/announcements", status_code=201)
def create_announcement(payload: AnnouncementIn, db: Session = Depends(get_db),
                        admin: Admin = Depends(get_current_admin)):
    announcement = Announcement(title=payload.title, body=payload.body)
    db.add(announcement)
    audit(db, admin, "announcement.create", announcement.id, {}, {"title": payload.title})
    db.commit()
    return {"id": announcement.id}


@router.get("/audit-logs")
def audit_logs(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
               admin: Admin = Depends(get_current_admin)):
    rows = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).scalars().all()
    return {
        "logs": [
            {"id": row.id, "actor_id": row.actor_id, "actor_type": row.actor_type, "action": row.action,
             "target": row.target, "before": row.before, "after": row.after,
             "created_at": row.created_at.isoformat() if row.created_at else None}
            for row in rows
        ]
    }


@router.get("/system")
def system_status(db: Session = Depends(get_db), admin: Admin = Depends(get_current_admin)):
    from ..services.ai import engine as ai

    failed_jobs = db.execute(select(func.count(ImportJob.id)).where(ImportJob.status == "failed")).scalar_one()
    running_jobs = db.execute(select(func.count(ImportJob.id)).where(ImportJob.status == "running")).scalar_one()
    return {
        "environment": settings.environment,
        "database": "ok",
        "ai": ai.status(),
        "telegram_storage": {"enabled": storage_enabled()},
        "jobs": {"failed": failed_jobs, "running": running_jobs},
        "users": db.execute(select(func.count(User.id))).scalar_one(),
        "questions": db.execute(select(func.count(Question.id))).scalar_one(),
        "rate_limiting": "in-process (move to Redis for multi-instance)",
        "webhook_secret_configured": bool(settings.telegram_webhook_secret),
    }
