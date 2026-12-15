"""Test configuration: isolated SQLite database, deterministic secrets."""
from __future__ import annotations

import os
import tempfile

DB_PATH = os.path.join(tempfile.gettempdir(), "rayno_test.db")
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)

os.environ.update(
    {
        "ENVIRONMENT": "test",
        "SECRET_KEY": "test-secret-key",
        "DATABASE_URL": f"sqlite:///{DB_PATH}",
        "ALLOW_DEV_LOGIN": "true",
        "ADMIN_EMAIL": "admin@test.local",
        "ADMIN_PASSWORD": "AdminTest123!",
        "TELEGRAM_BOT_TOKEN": "",
        "TELEGRAM_ADMIN_IDS": "8211773682",
        "AI_PROVIDER": "none",
        "PUBLIC_BASE_URL": "",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from apps.api.app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def student_token(client):
    response = client.post("/api/v1/auth/dev-login", json={"telegram_id": 900000001, "first_name": "Test"})
    assert response.status_code == 200, response.text
    return response.json()["token"]


@pytest.fixture(scope="session")
def student_headers(student_token):
    return {"Authorization": f"Bearer {student_token}"}


@pytest.fixture(scope="session")
def admin_headers(client):
    response = client.post(
        "/api/v1/admin/auth/login",
        json={"email": "admin@test.local", "password": "AdminTest123!"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}
