"""PDF ingestion: text extraction, MCQ parsing, duplicate checks, provenance."""
from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ContentSource, Document, ImportJob, Question, ReviewItem

QUESTION_START = re.compile(r"(?m)^\s*(\d{1,3})\s*[\.\)]\s+")
OPTION_MARKER = re.compile(r"\s*\(([a-dA-D1-4])\)\s*")
ANSWER_INLINE = re.compile(r"(?:Ans(?:wer)?\s*[:\-.]?\s*)([a-dA-D])\b", re.IGNORECASE)
EXPLANATION_INLINE = re.compile(r"(?:Explanation|Sol(?:ution)?)\s*[:\-.]\s*", re.IGNORECASE)
NOISE_LINES = re.compile(r"^(?:page\s*\d+|neet|rayno learn|\d+)$", re.IGNORECASE)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_pdf(data: bytes) -> Dict[str, Any]:
    """Extract per-page text. Scanned pages are reported so OCR can be queued."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # pragma: no cover - malformed file
            raise ValueError("PDF is encrypted and cannot be read") from exc

    pages: List[str] = []
    scanned_pages: List[int] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if len(text.strip()) < 40:
            scanned_pages.append(index)
        pages.append(text)
    return {"pages": pages, "page_count": len(pages), "scanned_pages": scanned_pages}


def _clean_line(line: str) -> str:
    line = line.replace("\u00a0", " ").replace("\ufb01", "fi").replace("\ufb02", "fl")
    return re.sub(r"[ \t]+", " ", line).strip()


def normalize_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text.lower())
    return re.sub(r"[^a-z0-9 ]", "", text).strip()


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()


def parse_questions(text: str, max_questions: int = 500) -> List[Dict[str, Any]]:
    """Split a paper into candidate MCQ drafts using layout heuristics.

    Uncertain parses are returned with explicit flags instead of being repaired
    silently; the admin review queue is the place where humans fix them.
    """
    cleaned_lines = []
    for raw in text.splitlines():
        line = _clean_line(raw)
        if not line or NOISE_LINES.match(line):
            continue
        cleaned_lines.append(line)
    text = "\n".join(cleaned_lines)

    matches = list(QUESTION_START.finditer(text))
    drafts: List[Dict[str, Any]] = []
    for index, match in enumerate(matches[:max_questions]):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[start:end].strip()
        number = match.group(1)

        option_matches = list(OPTION_MARKER.finditer(block))
        stem = block[: option_matches[0].start()].strip() if option_matches else block
        stem = re.sub(r"^\s*\d{1,3}\s*[\.\)]\s*", "", stem)

        options: List[Dict[str, str]] = []
        for position, option_match in enumerate(option_matches):
            key = option_match.group(1).upper()
            if key in {opt["key"] for opt in options}:
                continue
            option_end = option_matches[position + 1].start() if position + 1 < len(option_matches) else len(block)
            option_text = block[option_match.end() : option_end].strip()
            option_text = ANSWER_INLINE.split(option_text)[0].strip()
            option_text = EXPLANATION_INLINE.split(option_text)[0].strip()
            if option_text:
                options.append({"key": key, "text": option_text[:600]})

        answer_match = ANSWER_INLINE.search(block)
        answer_key = answer_match.group(1).upper() if answer_match else None
        explanation = None
        explanation_match = EXPLANATION_INLINE.search(block)
        if explanation_match:
            explanation = block[explanation_match.end() :].strip()[:2000] or None

        flags: List[str] = []
        if len(options) < 2:
            flags.append("options_not_detected")
        if not answer_key:
            flags.append("answer_not_detected")
        elif answer_key not in {option["key"] for option in options}:
            flags.append("answer_not_in_options")
        if len(stem) < 15:
            flags.append("stem_too_short")

        drafts.append(
            {
                "source_question_no": number,
                "stem": stem[:4000],
                "options": options,
                "correct_keys": [answer_key] if answer_key else [],
                "explanation": explanation,
                "flags": flags,
            }
        )
    return drafts


def find_duplicate(db: Session, stem: str, subject_id: Optional[str] = None,
                   threshold: float = 0.9) -> Optional[Tuple[Question, float]]:
    query = select(Question).where(Question.status != "archived")
    if subject_id:
        query = query.where(Question.subject_id == subject_id)
    best: Optional[Tuple[Question, float]] = None
    for question in db.execute(query.limit(2000)).scalars().all():
        score = similarity(stem, question.stem)
        if score >= threshold and (best is None or score > best[1]):
            best = (question, score)
    return best


def ingest_pdf(
    db: Session,
    *,
    filename: str,
    data: bytes,
    source_id: str,
    created_by: str,
    auto_publish: bool = False,
    storage_ref: Optional[str] = None,
    telegram_file_id: Optional[str] = None,
    telegram_message_id: Optional[int] = None,
    telegram_channel_id: Optional[str] = None,
    subject_id: Optional[str] = None,
    chapter_id: Optional[str] = None,
    document: Optional[Document] = None,
) -> Dict[str, Any]:
    source = db.get(ContentSource, source_id)
    if not source:
        raise ValueError("Unknown content source")
    if source.permission_status not in {"approved", "licensed"}:
        raise ValueError(
            "Source permission is not cleared for ingestion. "
            "Update the source permission status with evidence before importing."
        )

    digest = sha256_bytes(data)
    existing = db.execute(
        select(Document).where(Document.sha256 == digest)
    ).scalar_one_or_none()

    if document is not None and existing is not None and existing.id != document.id:
        raise ValueError("A different stored document already has this checksum")
    if document is None and existing is not None:
        # Bytes identical to a file already in the library: never import twice.
        raise ValueError("This exact file was already imported (checksum match).")

    document = document or existing or Document(
        source_id=source.id,
        filename=filename,
        mime_type="application/pdf",
        size_bytes=len(data),
        sha256=digest,
    )
    document.source_id = source.id
    if document.id is None:
        db.add(document)
    db.flush()

    job = ImportJob(source_id=source.id, document_id=document.id, status="running",
                    created_by=created_by, started_at=datetime.now(timezone.utc))
    db.add(job)
    db.flush()

    stats: Dict[str, Any] = {"drafts": 0, "created": 0, "duplicates": 0, "flagged": 0}
    try:
        extracted = extract_pdf(data)
        document.page_count = extracted["page_count"]
        document.storage_ref = storage_ref
        document.telegram_file_id = telegram_file_id
        document.telegram_message_id = telegram_message_id
        document.telegram_channel_id = telegram_channel_id
        document.status = "extracted" if not extracted["scanned_pages"] else "needs_ocr"
        stats["page_count"] = extracted["page_count"]
        stats["scanned_pages"] = extracted["scanned_pages"]

        all_text = "\n".join(extracted["pages"])
        drafts = parse_questions(all_text)
        stats["drafts"] = len(drafts)

        for draft in drafts:
            if len(draft["options"]) < 2:
                stats["flagged"] += 1
                continue
            duplicate = find_duplicate(db, draft["stem"], subject_id=subject_id)
            if duplicate:
                stats["duplicates"] += 1
                continue
            if not subject_id:
                stats["flagged"] += 1
                continue
            question = Question(
                subject_id=subject_id,
                chapter_id=chapter_id,
                stem=draft["stem"],
                options=draft["options"],
                correct_keys=draft["correct_keys"],
                explanation=draft["explanation"],
                status="approved" if auto_publish and draft["correct_keys"] and not draft["flags"] else "draft",
                source_id=source.id,
                source_title=source.name,
                source_question_no=draft["source_question_no"],
                provenance={
                    "source_id": source.id,
                    "source_title": source.name,
                    "import_job_id": job.id,
                    "document_id": document.id,
                    "extraction_method": "pypdf+heuristics",
                    "page_number": None,
                    "original_question_number": draft["source_question_no"],
                },
                created_by=created_by,
                is_demo=False,
            )
            db.add(question)
            db.flush()
            stats["created"] += 1
            if draft["flags"] or question.status != "approved":
                db.add(
                    ReviewItem(
                        question_id=question.id,
                        reason=", ".join(draft["flags"]) or "awaiting_verification",
                    )
                )

        job.status = "completed"
        job.stats = stats
        job.completed_at = datetime.now(timezone.utc)
        db.flush()
        return {"job_id": job.id, "document_id": document.id, "status": job.status, "stats": stats}
    except Exception as exc:
        job.status = "failed"
        job.error_summary = str(exc)[:2000]
        job.completed_at = datetime.now(timezone.utc)
        db.flush()
        raise
