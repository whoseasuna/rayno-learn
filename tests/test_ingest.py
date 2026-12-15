"""Dataset ingestion: normalisation, syllabus mapping, dedupe, PDF reuse, admin surface."""
from __future__ import annotations

import hashlib

import pytest

from tests.pdf_fixture import make_pdf

PHYSICS_ROW = {
    "row_idx": 0,
    "row": {
        "question": "A capacitor of 2 mF is charged to a potential of 5 V. What is the charge on the plate?",
        "choices": ["0.005 C", "0.01 C", "0.02 C", "0.5 C"],
        "answer": 1,
    },
}
PHYSICS_ROWS = [
    PHYSICS_ROW,
    {
        "row_idx": 1,
        "row": {
            "question": "A body starts from rest and accelerates uniformly at 2 m/s^2 for 5 s. How far does it travel?",
            "choices": ["10 m", "20 m", "25 m", "50 m"],
            "answer": 2,
        },
    },
    {
        "row_idx": 2,
        "row": {
            "question": "Two resistors of 3 ohm and 6 ohm are joined in parallel. What is the equivalent resistance?",
            "choices": ["9 ohm", "2 ohm", "4.5 ohm", "18 ohm"],
            "answer": 1,
        },
    },
]
BOTANY_ROW = {
    "row_idx": 101,
    "row": {
        "question": "During photosynthesis the Calvin cycle fixes carbon dioxide into sugar using ATP and NADPH.",
        "choices": ["True", "False", "Only at night", "Only in roots"],
        "answer": 0,
    },
}


def test_normalize_row_shapes_a_question():
    from apps.api.app.services.bulk_ingest import normalize_row

    candidate = normalize_row(PHYSICS_ROW, "high_school_physics")
    assert candidate is not None
    assert candidate["correct_keys"] == ["B"]
    assert [option["key"] for option in candidate["options"]] == ["A", "B", "C", "D"]
    assert candidate["row_index"] == 0


@pytest.mark.parametrize(
    "row",
    [
        {"row_idx": 9, "row": {"question": "too short", "choices": ["a", "b"], "answer": 0}},
        {"row_idx": 9, "row": {"question": "A perfectly good stem with enough characters.", "choices": [], "answer": 0}},
        {"row_idx": 9, "row": {"question": "A perfectly good stem with enough characters.", "choices": ["a", "b"], "answer": 5}},
    ],
)
def test_normalize_row_rejects_broken_rows(row):
    from apps.api.app.services.bulk_ingest import normalize_row

    assert normalize_row(row, "high_school_physics") is None


def test_ingest_creates_questions_once(client, monkeypatch):
    from apps.api.app.database import session_scope
    from apps.api.app.services import bulk_ingest

    monkeypatch.setattr(
        bulk_ingest,
        "fetch_mmlu_rows",
        lambda config, limit, split="test": PHYSICS_ROWS,
    )

    with session_scope() as db:
        first = bulk_ingest.ingest_mmlu(db, configs=["high_school_physics"], status="approved")
    assert first["created"] == 3
    assert first["fetched"] == 3

    with session_scope() as db:
        second = bulk_ingest.ingest_mmlu(db, configs=["high_school_physics"], status="approved")
    assert second["created"] == 0
    assert second["duplicates"] == 3


def test_questions_are_mapped_to_the_right_subject_and_chapter(client, monkeypatch):
    from apps.api.app.database import session_scope
    from apps.api.app.models import Chapter, Question, Subject
    from apps.api.app.services import bulk_ingest
    from sqlalchemy import select

    monkeypatch.setattr(
        bulk_ingest,
        "fetch_mmlu_rows",
        lambda config, limit, split="test": [BOTANY_ROW],
    )
    with session_scope() as db:
        bulk_ingest.ingest_mmlu(db, configs=["high_school_biology"], status="approved")

    with session_scope() as db:
        question = db.execute(
            select(Question).where(Question.source_question_no == "high_school_biology:101")
        ).scalar_one()
        subject = db.get(Subject, question.subject_id)
        chapter = db.get(Chapter, question.chapter_id) if question.chapter_id else None

    assert subject.name == "Botany"
    assert chapter is not None and "Photosynthesis" in chapter.name
    assert question.provenance["dataset"] == "cais/mmlu"
    assert question.provenance["license"] == "MIT"


def test_ingest_status_and_validation(client, admin_headers, monkeypatch):
    from apps.api.app.services import bulk_ingest

    status = client.get("/api/v1/admin/ingest/status", headers=admin_headers)
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["total"] >= 1
    assert "high_school_physics" in body["supported_configs"]
    assert "neet_core" in body["presets"]

    bad = client.post(
        "/api/v1/admin/ingest/mmlu",
        json={"configs": ["not_a_real_config"]},
        headers=admin_headers,
    )
    assert bad.status_code == 400

    started = {}

    def fake_run(**kwargs):
        started.update(kwargs)
        return True

    monkeypatch.setattr(bulk_ingest, "run_in_background", fake_run)
    ok = client.post(
        "/api/v1/admin/ingest/mmlu",
        json={"preset": "neet_core", "limit_per_config": 25},
        headers=admin_headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["started"] is True
    assert started["limit_per_config"] == 25
    assert started["preset"] == "neet_core"


def test_pdf_import_reuses_the_stored_document(client):
    """A bot upload stores the Document first; extraction must not reject its own file."""
    from sqlalchemy import select

    from apps.api.app.database import session_scope
    from apps.api.app.models import Document, Subject
    from apps.api.app.services.bulk_ingest import ensure_upload_source
    from apps.api.app.services.content import ingest_pdf

    data = make_pdf(
        [
            "1. What is the SI unit of force?",
            "(a) newton",
            "(b) joule",
            "(c) watt",
            "(d) pascal",
            "Ans: A",
            "2. Which gas is most abundant in the atmosphere?",
            "(a) oxygen",
            "(b) nitrogen",
            "(c) carbon dioxide",
            "(d) argon",
            "Ans: B",
        ]
    )
    digest = hashlib.sha256(data).hexdigest()

    with session_scope() as db:
        source = ensure_upload_source(db, "test")
        subject_id = db.execute(select(Subject).where(Subject.name == "Physics")).scalar_one().id
        document = Document(
            filename="paper.pdf",
            mime_type="application/pdf",
            size_bytes=len(data),
            sha256=digest,
            status="uploaded",
        )
        db.add(document)
        db.flush()

        first = ingest_pdf(
            db, filename="paper.pdf", data=data, source_id=source.id,
            created_by="test", subject_id=subject_id, document=document,
        )
        assert first["stats"]["created"] == 2

        second = ingest_pdf(
            db, filename="paper.pdf", data=data, source_id=source.id,
            created_by="test", subject_id=subject_id, document=document,
        )
        assert second["stats"]["created"] == 0
        assert second["stats"]["duplicates"] == 2
