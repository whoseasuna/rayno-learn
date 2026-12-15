"""Bulk question ingestion from openly licensed datasets.

The platform ships empty except for clearly labelled demo content, so a fresh
deployment has nothing to practise. This module fills the bank from public,
license-clean sources and records provenance for every row so an admin can audit
or archive anything that does not match the syllabus.

Design rules:

* Only datasets with an explicit licence are ingested, and the licence, URL and
  row index are stored on each question.
* Nothing is invented: text, options and answer keys come from the dataset.
* Import is idempotent. A stable fingerprint of the normalised stem is stored in
  the provenance, so re-running never duplicates a question.
* Import runs in a background thread and is safe to trigger from a cold start;
  a module lock keeps concurrent runs from doubling work.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Chapter, ContentSource, ImportJob, Question, Subject, Topic
from .content import normalize_text

logger = logging.getLogger(__name__)

MMLU_DATASET = "cais/mmlu"
MMLU_LICENSE = "MIT"
MMLU_HOMEPAGE = "https://huggingface.co/datasets/cais/mmlu"
MMLU_LICENSE_URL = "https://github.com/hendrycks/test/blob/master/LICENSE"
ROWS_ENDPOINT = "https://datasets-server.huggingface.co/rows"
PAGE_SIZE = 100

# MMLU config -> which syllabus subjects it may map onto. The first entry is the
# default; biology questions are routed to Botany or Zoology by chapter match.
MMLU_CONFIG_SUBJECTS: Dict[str, Tuple[str, ...]] = {
    "high_school_physics": ("Physics",),
    "conceptual_physics": ("Physics",),
    "college_physics": ("Physics",),
    "high_school_chemistry": ("Chemistry",),
    "college_chemistry": ("Chemistry",),
    "high_school_biology": ("Zoology", "Botany"),
    "college_biology": ("Zoology", "Botany"),
    "anatomy": ("Zoology",),
    "clinical_knowledge": ("Zoology",),
    "college_medicine": ("Zoology",),
    "professional_medicine": ("Zoology",),
    "medical_genetics": ("Zoology",),
    "virology": ("Zoology",),
    "nutrition": ("Zoology",),
    "human_aging": ("Zoology",),
}

# Enough rows to clear 1,000 usable questions on a fresh install.
MMLU_PRESETS: Dict[str, List[str]] = {
    "neet_core": [
        "high_school_physics",
        "conceptual_physics",
        "college_physics",
        "high_school_chemistry",
        "college_chemistry",
        "high_school_biology",
        "college_biology",
        "anatomy",
        "clinical_knowledge",
        "medical_genetics",
        "virology",
        "nutrition",
        "human_aging",
    ]
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "which", "are", "was", "were",
    "has", "have", "had", "not", "but", "you", "your", "its", "his", "her", "they",
    "their", "into", "than", "then", "when", "what", "who", "whom", "how", "why",
    "following", "incorrect", "correct", "true", "false", "most", "best", "least",
    "would", "could", "should", "about", "above", "after", "before", "during", "does",
    "can", "may", "one", "two", "three", "all", "any", "some", "such", "only", "also",
}

_STATE: Dict[str, Any] = {"running": False, "last": None}
_LOCK = threading.Lock()


def fingerprint(stem: str) -> str:
    """Stable identity for a question, independent of spacing and punctuation."""
    return hashlib.sha1(normalize_text(stem).encode()).hexdigest()[:20]


def _terms(text: str) -> set:
    return {
        token
        for token in re.findall(r"[a-z]{3,}", text.lower())
        if token not in STOPWORDS
    }


# --------------------------------------------------------------------------- #
# Remote fetching
# --------------------------------------------------------------------------- #
def fetch_mmlu_page(config: str, offset: int = 0, length: int = PAGE_SIZE,
                    split: str = "test", timeout: int = 30) -> Dict[str, Any]:
    query = urllib.parse.urlencode(
        {"dataset": MMLU_DATASET, "config": config, "split": split,
         "offset": offset, "length": length}
    )
    request = urllib.request.Request(
        f"{ROWS_ENDPOINT}?{query}", headers={"User-Agent": "RaynoLearn/1.0 (+ingest)"}
    )
    last_error: Optional[Exception] = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            logger.warning("mmlu fetch %s offset=%s failed (try %s): %s", config, offset, attempt + 1, exc)
    raise RuntimeError(f"Could not read {config} from Hugging Face: {last_error}")


def fetch_mmlu_rows(config: str, limit: int, split: str = "test") -> List[Dict[str, Any]]:
    """Page through a config until `limit` rows are collected (0 = everything)."""
    rows: List[Dict[str, Any]] = []
    offset = 0
    total = None
    while total is None or offset < total:
        page = fetch_mmlu_page(config, offset=offset, length=PAGE_SIZE, split=split)
        total = page.get("num_rows_total", 0)
        batch = page.get("rows", [])
        if not batch:
            break
        rows.extend(batch)
        offset += len(batch)
        if limit and len(rows) >= limit:
            return rows[:limit]
    return rows[:limit] if limit else rows


# --------------------------------------------------------------------------- #
# Normalisation and mapping
# --------------------------------------------------------------------------- #
def normalize_row(row: Dict[str, Any], config: str) -> Optional[Dict[str, Any]]:
    """Turn a dataset row into the platform's question shape, or drop it."""
    payload = row.get("row") or {}
    stem = (payload.get("question") or "").strip()
    choices = payload.get("choices") or []
    answer = payload.get("answer")

    if len(stem) < 15 or not isinstance(choices, list) or len(choices) < 2:
        return None
    if not isinstance(answer, int) or not 0 <= answer < len(choices):
        return None

    options = []
    for index, text in enumerate(choices[:4]):
        cleaned = re.sub(r"\s+", " ", str(text)).strip()
        if cleaned:
            options.append({"key": chr(ord("A") + len(options)), "text": cleaned[:600]})
    if len(options) < 2:
        return None
    correct_key = options[answer]["key"] if answer < len(options) else None
    if not correct_key:
        return None

    return {
        "stem": re.sub(r"\s+", " ", stem)[:4000],
        "options": options,
        "correct_keys": [correct_key],
        "config": config,
        "row_index": row.get("row_idx"),
        "split": "test",
    }


class ChapterMatcher:
    """Map free text onto the closest syllabus chapter, if there is one."""

    def __init__(self, db: Session):
        subjects = {subject.name: subject for subject in db.execute(select(Subject)).scalars().all()}
        chapters = db.execute(select(Chapter)).scalars().all()
        topics: Dict[str, List[str]] = {}
        for topic in db.execute(select(Topic)).scalars().all():
            topics.setdefault(topic.chapter_id, []).append(topic.name)

        self.by_subject: Dict[str, List[Tuple[Chapter, set]]] = {}
        names = {subject.id: subject.name for subject in subjects.values()}
        for chapter in chapters:
            subject_name = names.get(chapter.subject_id)
            if not subject_name:
                continue
            keywords = _terms(chapter.name) | _terms(" ".join(topics.get(chapter.id, [])))
            self.by_subject.setdefault(subject_name, []).append((chapter, keywords))
        self.subjects = subjects

    def best(self, text: str, subject_names: Sequence[str]) -> Tuple[Optional[str], Optional[str], int]:
        """Return (subject_name, chapter_id, score) for the best subject/chapter match."""
        terms = _terms(text)
        best_score = 0
        best_choice: Tuple[Optional[str], Optional[str]] = (None, None)
        for name in subject_names:
            for chapter, keywords in self.by_subject.get(name, []):
                score = len(terms & keywords)
                if score > best_score:
                    best_score = score
                    best_choice = (name, chapter.id)
        if best_score < 2:
            # No confident chapter: keep the question, drop the chapter link.
            for name in subject_names:
                if name in self.by_subject:
                    return name, None, best_score
            return (subject_names[0] if subject_names else None), None, 0
        return best_choice[0], best_choice[1], best_score


# --------------------------------------------------------------------------- #
# Source + dedupe helpers
# --------------------------------------------------------------------------- #
def ensure_mmlu_source(db: Session) -> ContentSource:
    source = db.execute(
        select(ContentSource).where(ContentSource.name == "MMLU (MIT) — Hugging Face")
    ).scalar_one_or_none()
    if source:
        return source
    source = ContentSource(
        name="MMLU (MIT) — Hugging Face",
        owner="Hendrycks et al. (cais/mmlu)",
        url=MMLU_HOMEPAGE,
        source_type="dataset",
        license_id=MMLU_LICENSE,
        permission_status="licensed",
        permitted_actions=["import", "display", "adapt"],
        attribution="MMLU, Hendrycks et al., MIT licence",
        evidence_ref=f"{MMLU_LICENSE_URL} (MIT) · dataset {MMLU_HOMEPAGE}",
        checked_at=datetime.now(timezone.utc),
        notes=(
            "Imported through the public Hugging Face datasets server. Questions are "
            "US high-school/college science items; admins should archive anything that "
            "falls outside the NEET syllabus."
        ),
    )
    db.add(source)
    db.flush()
    return source


def ensure_upload_source(db: Session, admin_ref: str) -> ContentSource:
    """Source for documents an administrator uploads through the bot."""
    source = db.execute(
        select(ContentSource).where(ContentSource.name == "Admin PDF uploads")
    ).scalar_one_or_none()
    if source:
        if source.permission_status not in {"approved", "licensed"}:
            source.permission_status = "approved"
        return source
    source = ContentSource(
        name="Admin PDF uploads",
        owner="Rayno Learn administrators",
        source_type="pyq_pdf",
        license_id="admin-asserted",
        permission_status="approved",
        permitted_actions=["import", "display"],
        attribution="Uploaded by a Rayno Learn administrator",
        evidence_ref=f"admin upload asserted at {admin_ref}",
        checked_at=datetime.now(timezone.utc),
        notes="The uploading admin asserts the right to use each document for practice content.",
    )
    db.add(source)
    db.flush()
    return source


def existing_fingerprints(db: Session) -> set:
    """Fingerprints of every live question, imported or authored."""
    prints = set()
    rows = db.execute(
        select(Question.stem, Question.provenance).where(Question.status != "archived")
    ).all()
    for stem, provenance in rows:
        if isinstance(provenance, dict) and provenance.get("fingerprint"):
            prints.add(provenance["fingerprint"])
        if stem:
            prints.add(fingerprint(stem))
    return prints


# --------------------------------------------------------------------------- #
# Ingestion
# --------------------------------------------------------------------------- #
def ingest_mmlu(
    db: Session,
    *,
    configs: Optional[Iterable[str]] = None,
    preset: str = "neet_core",
    limit_per_config: int = 0,
    status: str = "approved",
    created_by: str = "ingest:mmlu",
    split: str = "test",
) -> Dict[str, Any]:
    """Import MMLU rows into the question bank. Returns a stats payload."""
    selected = list(configs) if configs else list(MMLU_PRESETS.get(preset, []))
    unknown = [name for name in selected if name not in MMLU_CONFIG_SUBJECTS]
    if unknown:
        raise ValueError(f"Unsupported dataset config(s): {', '.join(unknown)}")
    if not selected:
        raise ValueError("No dataset configs selected")

    source = ensure_mmlu_source(db)
    matcher = ChapterMatcher(db)
    seen = existing_fingerprints(db)

    job = ImportJob(
        source_id=source.id,
        status="running",
        created_by=created_by,
        started_at=datetime.now(timezone.utc),
        stats={"dataset": MMLU_DATASET, "configs": selected, "limit_per_config": limit_per_config},
    )
    db.add(job)
    db.flush()

    stats: Dict[str, Any] = {
        "dataset": MMLU_DATASET,
        "license": MMLU_LICENSE,
        "configs": {},
        "fetched": 0,
        "created": 0,
        "duplicates": 0,
        "skipped": 0,
        "status": status,
    }

    try:
        for config in selected:
            per_config = {"fetched": 0, "created": 0, "duplicates": 0, "skipped": 0, "error": None}
            try:
                rows = fetch_mmlu_rows(config, limit_per_config, split=split)
            except Exception as exc:
                per_config["error"] = str(exc)[:400]
                stats["configs"][config] = per_config
                continue

            for row in rows:
                per_config["fetched"] += 1
                stats["fetched"] += 1
                candidate = normalize_row(row, config)
                if not candidate:
                    per_config["skipped"] += 1
                    stats["skipped"] += 1
                    continue

                marker = fingerprint(candidate["stem"])
                if marker in seen:
                    per_config["duplicates"] += 1
                    stats["duplicates"] += 1
                    continue
                seen.add(marker)

                subject_name, chapter_id, _ = matcher.best(
                    candidate["stem"] + " " + " ".join(option["text"] for option in candidate["options"]),
                    MMLU_CONFIG_SUBJECTS[config],
                )
                subject = matcher.subjects.get(subject_name or "")
                if not subject:
                    per_config["skipped"] += 1
                    stats["skipped"] += 1
                    continue

                db.add(
                    Question(
                        subject_id=subject.id,
                        chapter_id=chapter_id,
                        stem=candidate["stem"],
                        options=candidate["options"],
                        correct_keys=candidate["correct_keys"],
                        difficulty="medium",
                        status=status,
                        is_ai_generated=False,
                        is_demo=False,
                        source_id=source.id,
                        source_title=source.name,
                        source_question_no=f"{config}:{candidate['row_index']}",
                        provenance={
                            "dataset": MMLU_DATASET,
                            "config": config,
                            "split": split,
                            "row_index": candidate["row_index"],
                            "license": MMLU_LICENSE,
                            "license_url": MMLU_LICENSE_URL,
                            "homepage": MMLU_HOMEPAGE,
                            "fingerprint": marker,
                            "extraction_method": "dataset-import",
                            "import_job_id": job.id,
                            "retrieved_at": datetime.now(timezone.utc).isoformat(),
                        },
                        created_by=created_by,
                        published_at=datetime.now(timezone.utc) if status == "approved" else None,
                    )
                )
                per_config["created"] += 1
                stats["created"] += 1

            stats["configs"][config] = per_config
            db.flush()

        job.status = "completed"
        job.stats = {**(job.stats or {}), **stats}
        job.completed_at = datetime.now(timezone.utc)
        db.flush()
        stats["job_id"] = job.id
        return stats
    except Exception as exc:
        job.status = "failed"
        job.error_summary = str(exc)[:2000]
        job.completed_at = datetime.now(timezone.utc)
        db.flush()
        raise


def bank_status(db: Session) -> Dict[str, Any]:
    """Question-bank composition, for the admin panel and bot status commands."""
    by_status = dict(
        db.execute(select(Question.status, func.count(Question.id)).group_by(Question.status)).all()
    )
    by_source = dict(
        db.execute(
            select(Question.source_title, func.count(Question.id))
            .where(Question.status != "archived")
            .group_by(Question.source_title)
        ).all()
    )
    total = sum(count for stale, count in by_status.items() if stale != "archived")
    last_job = db.execute(
        select(ImportJob).order_by(ImportJob.created_at.desc()).limit(1)
    ).scalar_one_or_none()
    return {
        "total": int(total),
        "by_status": {key: int(value) for key, value in by_status.items()},
        "by_source": {str(key or "unknown"): int(value) for key, value in by_source.items()},
        "last_job": (
            {
                "id": last_job.id,
                "status": last_job.status,
                "created_at": last_job.created_at.isoformat() if last_job.created_at else None,
                "stats": last_job.stats,
                "error": last_job.error_summary,
            }
            if last_job
            else None
        ),
        "running": bool(_STATE.get("running")),
    }


def run_in_background(**kwargs: Any) -> bool:
    """Start an import thread. Returns False when one is already running."""
    with _LOCK:
        if _STATE.get("running"):
            return False
        _STATE.update({"running": True, "started_at": datetime.now(timezone.utc).isoformat(),
                       "result": None, "error": None})

    def worker() -> None:
        from ..database import session_scope

        try:
            with session_scope() as db:
                result = ingest_mmlu(db, **kwargs)
            with _LOCK:
                _STATE["result"] = result
            logger.info("dataset ingest finished: %s created", result.get("created"))
        except Exception as exc:
            logger.exception("dataset ingest failed")
            with _LOCK:
                _STATE["error"] = str(exc)
        finally:
            with _LOCK:
                _STATE["running"] = False
                _STATE["finished_at"] = datetime.now(timezone.utc).isoformat()

    threading.Thread(target=worker, name="rayno-ingest", daemon=True).start()
    return True


def top_up(target: int, created_by: str = "ingest:auto") -> bool:
    """Fill the bank to `target` approved questions, if it is below it."""
    from ..database import session_scope

    with session_scope() as db:
        approved = db.execute(
            select(func.count(Question.id)).where(
                Question.status == "approved", Question.is_demo.is_(False)
            )
        ).scalar_one()
    if approved >= target:
        return False
    return run_in_background(created_by=created_by, status="approved")
