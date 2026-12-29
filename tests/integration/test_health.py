# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
import os

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

os.environ.setdefault("APP_NAME", "xupyter-service")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("HOST", "127.0.0.1")
os.environ.setdefault("PORT", "8000")
os.environ.setdefault("API_PREFIX", "/api/v1")
os.environ.setdefault("CORS_ORIGINS", '["http://localhost:3000"]')
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("LOG_ENABLED", "false")
os.environ.setdefault("LOG_LEVEL", "INFO")
os.environ.setdefault("LOG_FORMAT", "json")
os.environ.setdefault("LOG_DESTINATION", "stdout")
os.environ.setdefault("LOG_MAX_BYTES", "10485760")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("RATE_LIMIT_REQUESTS", "120")
os.environ.setdefault("RATE_LIMIT_WINDOW_SECONDS", "60")

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402


def test_health() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert "service" in body
    assert isinstance(body["uptimeSeconds"], int)


def test_ready(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "database_url", "sqlite+aiosqlite:///:memory:")
    with TestClient(app) as client:
        response = client.get("/ready")
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert body["checks"][0]["name"] == "database"
    assert body["checks"][0]["status"] == "ok"


def test_root() -> None:
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["apiPrefix"] == "/api/v1"
    assert body["health"] == "/health"
    assert body["ready"] == "/ready"
    assert "name" in body
    assert "version" in body
