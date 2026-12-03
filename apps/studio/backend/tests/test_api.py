from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import fingerprint, health
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_healthz(client: TestClient) -> None:
    response = client.get("/api/healthz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["app"] == "OracleDock Studio Console"


def test_health_endpoint_returns_component_snapshot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {
        "generated_at": "2026-01-01T00:00:00+00:00",
        "overall": "unknown",
        "summary": {"pass": 0, "warn": 0, "fail": 0, "unknown": 1, "total": 1},
        "checks": [
            {
                "id": "docker_engine",
                "label": "Docker engine",
                "status": "unknown",
                "detail": "engine unreachable",
                "source": "docker version",
                "duration_ms": 1,
                "checked_at": "2026-01-01T00:00:00+00:00",
                "data": {},
            }
        ],
        "environment": {},
        "duration_ms": 1,
    }
    monkeypatch.setattr(health, "snapshot", lambda force=False: payload)

    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["overall"] == "unknown"
    assert body["checks"][0]["status"] == "unknown"
    assert body["summary"]["pass"] == 0


def test_fingerprint_endpoint_returns_identity_without_secrets(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {
        "generated_at": "2026-01-01T00:00:00+00:00",
        "fingerprint_id": "0123456789abcdef",
        "image": {"pinned": True, "digest": "a" * 64},
        "config": {
            "env_file": True,
            "env_example": True,
            "compose": True,
            "password_configured": True,
            "loopback_bind": True,
        },
        "initialization": {"count": 6, "combined_sha256": "b" * 64, "modules": []},
        "git": {"available": True, "commit_short": "e1d6154e53cd"},
        "docker": {"engine_available": False},
        "oracle": {"connected": False, "schema": "ORACLEDOCK_DEMO"},
        "host": {"system": "Windows"},
    }
    monkeypatch.setattr(fingerprint, "snapshot", lambda force=False: payload)

    response = client.get("/api/fingerprint")
    assert response.status_code == 200
    body = response.json()
    assert body["fingerprint_id"] == "0123456789abcdef"
    assert body["image"]["pinned"] is True
    assert body["config"]["password_configured"] is True


def test_sql_endpoint_rejects_mutation(client: TestClient) -> None:
    response = client.post(
        "/api/sql",
        json={"sql": "DELETE FROM employees", "max_rows": 10},
    )
    assert response.status_code == 400
    assert "SELECT" in response.json()["detail"]


def test_sql_endpoint_rejects_multiple_statements(client: TestClient) -> None:
    response = client.post(
        "/api/sql",
        json={"sql": "SELECT 1 FROM dual; SELECT 2 FROM dual", "max_rows": 10},
    )
    assert response.status_code == 400
    assert "one" in response.json()["detail"].lower()


def test_sql_endpoint_validates_row_cap(client: TestClient) -> None:
    response = client.post(
        "/api/sql",
        json={"sql": "SELECT 1 FROM dual", "max_rows": 5000},
    )
    assert response.status_code == 422


def test_acceptance_report(client: TestClient) -> None:
    response = client.get("/api/acceptance")
    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"]["total"] == 6
    assert len(payload["items"]) == 6
    assert all(item["status"] in {"pass", "pending", "fail"} for item in payload["items"])


def test_audit_and_history_are_limited(client: TestClient) -> None:
    audit = client.get("/api/audit", params={"limit": 5})
    assert audit.status_code == 200
    assert len(audit.json()["events"]) <= 5

    history = client.get("/api/sql/history", params={"limit": 5})
    assert history.status_code == 200
    assert len(history.json()["queries"]) <= 5
