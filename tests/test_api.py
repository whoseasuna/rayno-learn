"""End-to-end API tests: auth, leakage protection, practice, tests, admin flow."""
from __future__ import annotations

import pytest


def test_health(client):
    assert client.get("/healthz").json()["status"] == "ok"


def test_telegram_init_data_rejects_tampering():
    from apps.api.app.security import validate_telegram_init_data

    assert validate_telegram_init_data("hash=deadbeef&auth_date=1&user=%7B%22id%22%3A1%7D", "123:abc") is None


def test_dev_login_and_profile(client, student_headers):
    response = client.get("/api/v1/auth/me", headers=student_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["telegram_id"] == 900000001
    assert body["entitlements"]["plan_code"] == "free"


def test_subjects_catalogue(client, student_headers):
    response = client.get("/api/v1/subjects", headers=student_headers)
    assert response.status_code == 200
    subjects = response.json()["subjects"]
    names = {subject["name"] for subject in subjects}
    assert {"Physics", "Chemistry", "Botany", "Zoology"}.issubset(names)
    assert any(chapter["question_count"] > 0 for subject in subjects for chapter in subject["chapters"])


def test_practice_hides_answers_then_reveals_on_submit(client, student_headers):
    start = client.post("/api/v1/practice/sessions", json={"count": 5}, headers=student_headers)
    assert start.status_code == 201, start.text
    attempt = start.json()
    assert attempt["questions"]
    for question in attempt["questions"]:
        assert "correct_keys" not in question
        assert "explanation" not in question

    attempt_id = attempt["id"]
    question = attempt["questions"][0]
    save = client.post(
        f"/api/v1/attempts/{attempt_id}/answers",
        json={"question_id": question["id"], "selected": [question["options"][0]["key"]], "time_spent_seconds": 20},
        headers=student_headers,
    )
    assert save.status_code == 200

    submitted = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=student_headers)
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["correct_count"] + result["incorrect_count"] + result["unattempted_count"] == len(attempt["questions"])
    assert result["questions"][0]["correct_keys"]

    # Resubmission is idempotent and does not change the score.
    again = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=student_headers)
    assert again.json()["score"] == result["score"]


def test_answer_must_belong_to_question(client, student_headers):
    start = client.post("/api/v1/practice/sessions", json={"count": 2}, headers=student_headers)
    attempt = start.json()
    bad = client.post(
        f"/api/v1/attempts/{attempt['id']}/answers",
        json={"question_id": attempt["questions"][0]["id"], "selected": ["Z"]},
        headers=student_headers,
    )
    assert bad.status_code == 400
    client.post(f"/api/v1/attempts/{attempt['id']}/submit", headers=student_headers)


def test_difficulty_rating_requires_attempt_and_updates(client):
    # A dedicated student: the rating gate is per (student, question), so reusing the
    # shared student made this test depend on which questions earlier tests answered.
    login = client.post("/api/v1/auth/dev-login", json={"telegram_id": 900000042, "first_name": "Rater"})
    assert login.status_code == 200, login.text
    student_headers = {"Authorization": f"Bearer {login.json()['token']}"}

    start = client.post("/api/v1/practice/sessions", json={"count": 3}, headers=student_headers)
    attempt = start.json()
    question_id = attempt["questions"][0]["id"]

    early = client.post(
        f"/api/v1/questions/{question_id}/difficulty-rating",
        json={"rating": 5},
        headers=student_headers,
    )
    assert early.status_code == 400

    # A rating requires the student to have actually answered this question.
    answered = client.post(
        f"/api/v1/attempts/{attempt['id']}/answers",
        json={"question_id": question_id, "selected": [attempt["questions"][0]["options"][0]["key"]]},
        headers=student_headers,
    )
    assert answered.status_code == 200
    client.post(f"/api/v1/attempts/{attempt['id']}/submit", headers=student_headers)
    first = client.post(
        f"/api/v1/questions/{question_id}/difficulty-rating", json={"rating": 2}, headers=student_headers
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"/api/v1/questions/{question_id}/difficulty-rating", json={"rating": 4}, headers=student_headers
    )
    assert second.status_code == 200

    summary = client.get(f"/api/v1/questions/{question_id}/difficulty-summary", headers=student_headers)
    body = summary.json()
    assert body["my_rating"] == 4
    assert body["sufficient_sample"] is False  # single rater: not enough evidence


def test_streak_and_achievements(client, student_headers):
    streak = client.get("/api/v1/streaks/me", headers=student_headers).json()
    assert "current_streak" in streak
    assert streak["today_questions"] >= 1

    achievements = client.get("/api/v1/achievements/me", headers=student_headers).json()["achievements"]
    assert any(item["code"] == "first_practice" and item["unlocked"] for item in achievements)


def test_leaderboard_privacy(client, student_headers):
    client.patch(
        "/api/v1/leaderboards/preferences",
        json={"opted_in": False, "display_name": None},
        headers=student_headers,
    )
    board = client.get("/api/v1/leaderboards?period=weekly", headers=student_headers)
    assert board.status_code == 200
    entries = board.json()["entries"]
    for entry in entries:
        assert not entry["name"].startswith("Test")  # opted out -> anonymised


def test_analytics_overview(client, student_headers):
    response = client.get("/api/v1/analytics/overview", headers=student_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["totals"]["questions_attempted"] >= 1
    assert "subjects" in body


def test_admin_requires_role(client):
    assert client.get("/api/v1/admin/overview").status_code == 401


def test_admin_question_review_flow(client, admin_headers):
    subjects = client.get("/api/v1/admin/subjects", headers=admin_headers)
    subject_id = subjects.json()["subjects"][0]["id"]

    created = client.post(
        "/api/v1/admin/questions",
        json={
            "subject_id": subject_id,
            "stem": "What is the SI unit of electric current?",
            "difficulty": "easy",
            "options": [
                {"key": "A", "text": "Volt"},
                {"key": "B", "text": "Ampere"},
                {"key": "C", "text": "Ohm"},
                {"key": "D", "text": "Watt"},
            ],
            "correct_keys": ["B"],
            "explanation": "The ampere is the SI base unit of electric current.",
            "status": "draft",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    question_id = created.json()["question"]["id"]

    queue = client.get("/api/v1/admin/review-queue", headers=admin_headers)
    items = queue.json()["items"]
    review = next(item for item in items if item["question"]["id"] == question_id)
    approved = client.post(
        f"/api/v1/admin/reviews/{review['id']}/approve",
        json={"notes": "verified"},
        headers=admin_headers,
    )
    assert approved.status_code == 200
    assert approved.json()["question_status"] == "approved"

    logs = client.get("/api/v1/admin/audit-logs", headers=admin_headers).json()["logs"]
    assert any(log["action"] == "review.approve" for log in logs)


def test_admin_question_answer_validation(client, admin_headers):
    subjects = client.get("/api/v1/admin/subjects", headers=admin_headers).json()["subjects"]
    response = client.post(
        "/api/v1/admin/questions",
        json={
            "subject_id": subjects[0]["id"],
            "stem": "Invalid option test question",
            "options": [{"key": "A", "text": "one"}, {"key": "B", "text": "two"}],
            "correct_keys": ["D"],
        },
        headers=admin_headers,
    )
    assert response.status_code == 400


def test_source_permission_gate_blocks_ingest():
    from apps.api.app.database import SessionLocal
    from apps.api.app.models import ContentSource
    from apps.api.app.services.content import ingest_pdf

    db = SessionLocal()
    source = ContentSource(name="Unverified source", permission_status="pending")
    db.add(source)
    db.commit()
    try:
        with pytest.raises(ValueError):
            ingest_pdf(
                db, filename="x.pdf", data=b"%PDF-1.4 empty", source_id=source.id,
                created_by="test", subject_id="none",
            )
    finally:
        db.delete(source)
        db.commit()
        db.close()


def test_test_series_flow(client, admin_headers, student_headers):
    bank = client.get("/api/v1/admin/questions?status=approved&page_size=10", headers=admin_headers).json()
    question_ids = [item["id"] for item in bank["items"]][:3]
    assert question_ids

    created = client.post(
        "/api/v1/admin/tests",
        json={
            "title": "Mini chapter test",
            "duration_minutes": 15,
            "correct_marks": 4,
            "negative_marks": 1,
            "question_ids": question_ids,
            "plan_code": "free",
            "publish_results": True,
            "release_solutions": True,
            "status": "published",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    test_id = created.json()["id"]
    assert client.post(f"/api/v1/admin/tests/{test_id}/publish", headers=admin_headers).status_code == 200

    listed = client.get("/api/v1/tests", headers=student_headers).json()["tests"]
    assert any(item["id"] == test_id for item in listed)

    started = client.post(f"/api/v1/tests/{test_id}/start", headers=student_headers)
    assert started.status_code == 201, started.text
    attempt = started.json()
    assert attempt["remaining_seconds"] > 0

    submitted = client.post(f"/api/v1/attempts/{attempt['id']}/submit", headers=student_headers)
    assert submitted.status_code == 200
    assert submitted.json()["max_score"] == 4 * len(question_ids)

    # Attempt limit is enforced server-side.
    again = client.post(f"/api/v1/tests/{test_id}/start", headers=student_headers)
    assert again.status_code == 409
