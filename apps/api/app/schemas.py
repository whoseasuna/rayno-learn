"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
class TelegramAuthIn(BaseModel):
    init_data: str = Field(min_length=1)


class DevLoginIn(BaseModel):
    telegram_id: int
    first_name: str = "Student"


class AdminLoginIn(BaseModel):
    email: str
    password: str


# --------------------------------------------------------------------------- #
# Profile
# --------------------------------------------------------------------------- #
class ProfileUpdateIn(BaseModel):
    timezone: Optional[str] = None
    daily_goal: Optional[int] = Field(default=None, ge=5, le=300)
    target_exam_date: Optional[date] = None


# --------------------------------------------------------------------------- #
# Practice
# --------------------------------------------------------------------------- #
class PracticeStartIn(BaseModel):
    subject_id: Optional[str] = None
    chapter_ids: List[str] = Field(default_factory=list)
    topic_ids: List[str] = Field(default_factory=list)
    count: int = Field(default=10, ge=1, le=90)
    difficulty: Optional[str] = None  # easy|medium|hard
    timed_minutes: Optional[int] = Field(default=None, ge=1, le=240)
    include_bookmarked: bool = False
    revision_only: bool = False


class AnswerIn(BaseModel):
    question_id: str
    selected: List[str] = Field(default_factory=list)
    time_spent_seconds: int = Field(default=0, ge=0, le=7200)
    marked_for_review: bool = False

    @field_validator("selected")
    @classmethod
    def clean_selected(cls, value: List[str]) -> List[str]:
        return [str(item).strip().upper() for item in value if str(item).strip()][:4]


class RatingIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    attempt_id: Optional[str] = None


class ReportIn(BaseModel):
    reason: str = Field(pattern="^(wrong_answer|ambiguous|typo|broken_diagram|rights_concern|other)$")
    note: Optional[str] = Field(default=None, max_length=1000)


class LeaderboardPrefIn(BaseModel):
    opted_in: bool
    display_name: Optional[str] = Field(default=None, max_length=40)


# --------------------------------------------------------------------------- #
# Community submissions
# --------------------------------------------------------------------------- #
class SubmissionIn(BaseModel):
    subject_id: str
    chapter_id: Optional[str] = None
    stem: str = Field(min_length=10, max_length=4000)
    options: List[Dict[str, str]] = Field(min_length=2, max_length=6)
    correct_keys: List[str] = Field(min_length=1, max_length=4)
    explanation: Optional[str] = Field(default=None, max_length=4000)
    source_note: Optional[str] = Field(default=None, max_length=500)
    declaration: bool = False

    @field_validator("options")
    @classmethod
    def valid_options(cls, value: List[Dict[str, str]]) -> List[Dict[str, str]]:
        cleaned = []
        for index, option in enumerate(value):
            text = (option.get("text") or "").strip()
            if not text:
                raise ValueError("Option text cannot be empty")
            key = (option.get("key") or chr(65 + index)).strip().upper()
            cleaned.append({"key": key, "text": text})
        return cleaned


# --------------------------------------------------------------------------- #
# Admin: questions & tests
# --------------------------------------------------------------------------- #
class QuestionIn(BaseModel):
    subject_id: str
    chapter_id: Optional[str] = None
    topic_id: Optional[str] = None
    stem: str = Field(min_length=5)
    question_type: str = "single_correct"
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    options: List[Dict[str, str]]
    correct_keys: List[str]
    explanation: Optional[str] = None
    source_id: Optional[str] = None
    source_title: Optional[str] = None
    source_page: Optional[int] = None
    source_question_no: Optional[str] = None
    status: str = "draft"


class QuestionPatchIn(BaseModel):
    stem: Optional[str] = None
    difficulty: Optional[str] = Field(default=None, pattern="^(easy|medium|hard)$")
    options: Optional[List[Dict[str, str]]] = None
    correct_keys: Optional[List[str]] = None
    explanation: Optional[str] = None
    chapter_id: Optional[str] = None
    topic_id: Optional[str] = None
    status: Optional[str] = None
    change_reason: Optional[str] = None


class TestIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: Optional[str] = None
    test_type: str = "mock"
    duration_minutes: int = Field(default=60, ge=1, le=300)
    correct_marks: float = 4.0
    negative_marks: float = 1.0
    unattempted_marks: float = 0.0
    attempt_limit: int = Field(default=1, ge=1, le=10)
    plan_code: str = "free"
    availability_start: Optional[datetime] = None
    availability_end: Optional[datetime] = None
    randomize_questions: bool = False
    release_solutions: bool = False
    syllabus_note: Optional[str] = None
    instructions: Optional[str] = None
    question_ids: List[str] = Field(default_factory=list)
    publish_results: bool = True
    status: str = "draft"


class TestPatch(BaseModel):
    """Partial test update: only provided fields are changed."""

    title: Optional[str] = Field(default=None, min_length=3, max_length=200)
    description: Optional[str] = None
    test_type: Optional[str] = None
    duration_minutes: Optional[int] = Field(default=None, ge=1, le=300)
    correct_marks: Optional[float] = None
    negative_marks: Optional[float] = None
    unattempted_marks: Optional[float] = None
    attempt_limit: Optional[int] = Field(default=None, ge=1, le=10)
    plan_code: Optional[str] = None
    availability_start: Optional[datetime] = None
    availability_end: Optional[datetime] = None
    randomize_questions: Optional[bool] = None
    release_solutions: Optional[bool] = None
    syllabus_note: Optional[str] = None
    instructions: Optional[str] = None
    question_ids: Optional[List[str]] = None
    publish_results: Optional[bool] = None
    status: Optional[str] = None


class SourceIn(BaseModel):
    name: str
    owner: Optional[str] = None
    url: Optional[str] = None
    source_type: str = "other"
    license_id: Optional[str] = None
    permission_status: str = "pending"
    permitted_actions: List[str] = Field(default_factory=list)
    attribution: Optional[str] = None
    evidence_ref: Optional[str] = None
    notes: Optional[str] = None


class SourcePermissionIn(BaseModel):
    permission_status: str
    permitted_actions: List[str] = Field(default_factory=list)
    evidence_ref: Optional[str] = None
    notes: Optional[str] = None


class PlanIn(BaseModel):
    code: str
    name: str
    price_cents: int = 0
    currency: str = "INR"
    duration_days: int = 30
    benefits: List[str] = Field(default_factory=list)
    limits: Dict[str, Any] = Field(default_factory=dict)
    active: bool = True
    sort_order: int = 0


class ReviewDecisionIn(BaseModel):
    notes: Optional[str] = None


class DifficultyReviewIn(BaseModel):
    decision: str = Field(pattern="^(accept|reject|more_review)$")
    difficulty: Optional[str] = Field(default=None, pattern="^(easy|medium|hard)$")
    reason: Optional[str] = None


class AnnouncementIn(BaseModel):
    title: str
    body: str


class ImportPdfIn(BaseModel):
    source_id: str
    auto_publish: bool = False


class DatasetIngestIn(BaseModel):
    preset: str = "neet_core"
    configs: Optional[List[str]] = None
    limit_per_config: int = Field(default=0, ge=0, le=2000)
    status: str = Field(default="approved", pattern="^(approved|draft|review)$")
