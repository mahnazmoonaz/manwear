from fastapi.testclient import TestClient

from app.main import app
from app.services import health as health_service

client = TestClient(app)


def test_health_reports_ok_when_database_up(monkeypatch):
    monkeypatch.setattr(health_service, "check_database", lambda: True)
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "up"}


def test_health_still_answers_when_database_down(monkeypatch):
    monkeypatch.setattr(health_service, "check_database", lambda: False)
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["database"] == "down"
