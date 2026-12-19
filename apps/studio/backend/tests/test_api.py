from __future__ import annotations

import hashlib
import os
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import backups, fingerprint, health, store
from app.main import app
from conftest import login


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        login(test_client)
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


def test_audit_endpoint_filters_and_reports_chain_state(client: TestClient) -> None:
    page = client.get("/api/audit", params={"limit": 3, "offset": 0})
    assert page.status_code == 200
    body = page.json()
    assert len(body["events"]) <= 3
    assert isinstance(body["total"], int)
    assert isinstance(body["actions"], list)
    assert isinstance(body["statuses"], list)

    unfiltered = client.get("/api/audit", params={"limit": 1}).json()
    if unfiltered["actions"]:
        action = unfiltered["actions"][0]
        filtered = client.get("/api/audit", params={"action": action, "limit": 5})
        assert filtered.status_code == 200
        assert all(event["action"] == action for event in filtered.json()["events"])

    proof = client.get("/api/audit/verify")
    assert proof.status_code == 200
    state = proof.json()
    assert state["valid"] is True
    assert state["chain_valid"] is True
    assert isinstance(state["checked"], int)
    assert isinstance(state["legacy"], int)
    assert isinstance(state["signed"], int)
    assert isinstance(state["unsigned"], int)
    assert "chain_head" in state
    assert "key_id" in state

    key = client.get("/api/audit/key")
    assert key.status_code == 200
    key_body = key.json()
    assert key_body["algorithm"] == "Ed25519"
    assert "BEGIN PUBLIC KEY" in key_body["public_pem"]
    assert "PRIVATE KEY" not in str(key_body)

    bundle = client.get("/api/audit/export")
    assert bundle.status_code == 200
    payload = bundle.json()
    assert payload["format"] == "oracledock-audit-bundle"
    assert payload["key"]["key_id"] == key_body["key_id"]
    assert isinstance(payload["events"], list)


def test_backup_schedules_api_round_trip(client: TestClient) -> None:
    response = client.get("/api/backups/schedules")
    assert response.status_code == 200
    body = response.json()
    assert "schedules" in body and "scheduler" in body
    assert isinstance(body["schedules"], list)

    created = client.post(
        "/api/backups/schedules",
        json={
            "name": "api-test-schedule",
            "kind": "daily",
            "run_at": "03:30",
            "enabled": True,
            "retention_keep": 3,
            "auto_prune": False,
            "catch_up": "skip",
        },
    )
    assert created.status_code == 200
    schedule = created.json()["schedule"]
    schedule_id = schedule["id"]
    try:
        assert schedule["name"] == "api-test-schedule"
        assert schedule["kind"] == "daily"
        assert schedule["run_at"] == "03:30"
        assert schedule["enabled"] is True
        assert schedule["retention_keep"] == 3
        assert schedule["catch_up"] == "skip"
        assert schedule["next_run_at"] is not None

        updated = client.put(
            f"/api/backups/schedules/{schedule_id}",
            json={"enabled": False, "retention_keep": 4},
        )
        assert updated.status_code == 200
        saved = updated.json()["schedule"]
        assert saved["enabled"] is False
        assert saved["retention_keep"] == 4
        assert saved["next_run_at"] is None

        skipped = client.post(f"/api/backups/schedules/{schedule_id}/skip")
        assert skipped.status_code == 200

        duplicate = client.post(
            "/api/backups/schedules",
            json={"name": "api-test-schedule"},
        )
        assert duplicate.status_code == 409

        invalid = client.post(
            "/api/backups/schedules",
            json={"kind": "weekly", "enabled": True},
        )
        assert invalid.status_code == 400

        missing = client.put(
            "/api/backups/schedules/999999",
            json={"enabled": True},
        )
        assert missing.status_code == 404
    finally:
        client.delete(f"/api/backups/schedules/{schedule_id}")

    gone = client.get("/api/backups/schedules")
    assert all(item["id"] != schedule_id for item in gone.json()["schedules"])


def _make_dump(directory, name: str, age_minutes: int) -> None:
    path = directory / name
    content = f"dump:{name}".encode("utf-8")
    path.write_bytes(content)
    (directory / f"{name}.sha256").write_text(
        f"{hashlib.sha256(content).hexdigest()}  {name}\n", encoding="utf-8"
    )
    stamp = time.time() - age_minutes * 60
    os.utime(path, (stamp, stamp))


def test_retention_api_preview_and_confirmed_apply(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    directory = tmp_path / "backups"
    directory.mkdir()
    monkeypatch.setattr(backups, "settings", SimpleNamespace(backups_dir=directory))
    _make_dump(directory, "old.dmp", 50)
    _make_dump(directory, "middle.dmp", 40)
    _make_dump(directory, "new.dmp", 30)

    preview = client.post("/api/backups/retention/preview", json={"keep": 1})
    assert preview.status_code == 200
    retention = preview.json()["retention"]
    assert retention["keep_names"] == ["new.dmp"]
    assert [item["name"] for item in retention["delete"]] == [
        "middle.dmp",
        "old.dmp",
    ]

    refused = client.post(
        "/api/backups/retention/apply", json={"keep": 1, "confirm": "NO"}
    )
    assert refused.status_code == 400
    assert (directory / "old.dmp").is_file()

    applied = client.post(
        "/api/backups/retention/apply", json={"keep": 1, "confirm": "PRUNE"}
    )
    assert applied.status_code == 200
    result = applied.json()["retention"]
    assert sorted(result["deleted"]) == ["middle.dmp", "old.dmp"]
    assert (directory / "new.dmp").is_file()
    assert not (directory / "old.dmp").exists()



def _busy_backup_job() -> str:
    job = store.create_job("backup", {"trigger": "test"})
    store.update_job(job["id"], status="running", started_at=store.now())
    return job["id"]


def _finish_job(job_id: str) -> None:
    store.update_job(job_id, status="cancelled", finished_at=store.now())


def test_schedule_run_now_returns_409_while_backup_busy(client: TestClient) -> None:
    created = client.post(
        "/api/backups/schedules",
        json={
            "name": "busy-check-schedule",
            "kind": "interval",
            "interval_hours": 24,
            "enabled": False,
        },
    )
    assert created.status_code == 200
    schedule_id = created.json()["schedule"]["id"]
    job_id = _busy_backup_job()
    try:
        response = client.post(f"/api/backups/schedules/{schedule_id}/run")
        assert response.status_code == 409
    finally:
        _finish_job(job_id)
        client.delete(f"/api/backups/schedules/{schedule_id}")


def test_retention_apply_returns_409_while_backup_busy(client: TestClient) -> None:
    job_id = _busy_backup_job()
    try:
        response = client.post(
            "/api/backups/retention/apply",
            json={"keep": 5, "confirm": "PRUNE"},
        )
        assert response.status_code == 409
    finally:
        _finish_job(job_id)


def test_backup_run_returns_400_when_disk_guard_blocks(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    directory = tmp_path / "backups"
    directory.mkdir()
    monkeypatch.setattr(
        backups,
        "settings",
        SimpleNamespace(backups_dir=directory, backup_min_free_gb=10**9),
    )
    response = client.post("/api/backups/run")
    assert response.status_code == 400
    assert "Insufficient disk space" in response.json()["detail"]


def test_retention_api_history_keep(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    directory = tmp_path / "backups"
    directory.mkdir()
    monkeypatch.setattr(
        backups,
        "settings",
        SimpleNamespace(backups_dir=directory),
    )
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "api_hist.db")
    store.init_db()
    # The session row lives in the module-scoped database, so re-authenticate
    # against the freshly swapped one.
    login(client)

    (directory / "restore_old.log").write_text("old\n", encoding="utf-8")
    old_stamp = time.time() - 3600
    os.utime(directory / "restore_old.log", (old_stamp, old_stamp))
    (directory / "restore_new.log").write_text("new\n", encoding="utf-8")
    for stamp in ("2026-01-01T00:00:00+00:00", "2026-01-02T00:00:00+00:00"):
        job = store.create_job("backup", {"trigger": "test"})
        store.update_job(
            job["id"],
            status="succeeded",
            finished_at=store.now(),
            created_at=stamp,
        )

    preview = client.post(
        "/api/backups/retention/preview",
        json={"keep": 5, "history_keep": 1},
    )
    assert preview.status_code == 200
    history = preview.json()["retention"]["history"]
    assert history["restore_logs"]["delete"][0]["name"] == "restore_old.log"
    assert history["jobs"]["delete_count"] == 1

    applied = client.post(
        "/api/backups/retention/apply",
        json={"keep": 5, "history_keep": 1, "confirm": "PRUNE"},
    )
    assert applied.status_code == 200
    result = applied.json()["retention"]
    assert result["history"]["restore_logs_deleted"] == ["restore_old.log"]
    assert result["history"]["jobs_deleted"] == 1
    assert (directory / "restore_new.log").is_file()
    assert not (directory / "restore_old.log").exists()
    # history_keep=1 retains the newest finished job row.
    assert store.finished_jobs_count() == 1
