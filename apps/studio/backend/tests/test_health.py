from __future__ import annotations

from typing import Any

from app import health


def _reset_cache() -> None:
    health._CACHE["ts"] = 0.0
    health._CACHE["data"] = None


def _config_ok() -> dict[str, Any]:
    return {
        "env_file": True,
        "env_example": True,
        "password_configured": True,
        "loopback_bind": True,
        "digest_pinned": True,
    }


def _inventory_with_checksum() -> dict[str, Any]:
    return {
        "directory": "backups",
        "exists": True,
        "dumps": [
            {
                "name": "oracledock_demo_20260101T000000Z.dmp",
                "size_bytes": 1024,
                "modified": "2026-01-01T00:00:00+00:00",
                "checksum": "a" * 64,
                "checksum_verified": True,
            }
        ],
    }


def test_health_reports_unknown_when_docker_is_unavailable(monkeypatch) -> None:
    _reset_cache()
    monkeypatch.setattr(
        health.docker_state,
        "engine_probe",
        lambda *args, **kwargs: {
            "available": False,
            "server_version": None,
            "error": "engine unreachable",
            "latency_ms": 1,
        },
    )
    monkeypatch.setattr(
        health,
        "_listener_probe",
        lambda: {
            "open": False,
            "host": "127.0.0.1",
            "port": 1521,
            "error": "connection refused",
            "latency_ms": 1,
        },
    )
    monkeypatch.setattr(
        health,
        "_database_probe",
        lambda: {
            "connected": False,
            "pdb": None,
            "db_name": None,
            "version": None,
            "tables": None,
            "schema": "ORACLEDOCK_DEMO",
            "error": "offline",
            "latency_ms": 1,
        },
    )
    monkeypatch.setattr(
        health,
        "_disk_usage",
        lambda: {"free_bytes": 50 * 1024**3, "total_bytes": 100 * 1024**3, "free_gb": 50.0},
    )
    monkeypatch.setattr(health, "_backup_inventory", _inventory_with_checksum)
    monkeypatch.setattr(health, "_config_state", _config_ok)

    data = health.snapshot(force=True)
    checks = {item["id"]: item for item in data["checks"]}

    assert checks["docker_engine"]["status"] == "unknown"
    assert checks["container"]["status"] == "unknown"
    assert checks["volume"]["status"] == "unknown"
    assert checks["oracle_listener"]["status"] == "fail"
    assert checks["database"]["status"] == "fail"
    assert checks["pdb"]["status"] == "unknown"
    assert checks["schema"]["status"] == "unknown"
    assert data["overall"] == "fail"
    assert data["environment"]["docker_available"] is False


def test_health_passes_only_when_every_component_is_available(monkeypatch) -> None:
    _reset_cache()
    monkeypatch.setattr(
        health.docker_state,
        "engine_probe",
        lambda *args, **kwargs: {
            "available": True,
            "server_version": "27.0.0",
            "error": None,
            "latency_ms": 2,
        },
    )
    monkeypatch.setattr(
        health.docker_state,
        "docker_snapshot",
        lambda *args, **kwargs: {
            "latency_ms": 4,
            "container": {
                "name": "oracledock-oracle",
                "exists": True,
                "status": "running",
                "health": "healthy",
            },
            "volume": {"name": "oracledock_oracle_data", "exists": True},
        },
    )
    monkeypatch.setattr(
        health,
        "_listener_probe",
        lambda: {"open": True, "host": "127.0.0.1", "port": 1521, "error": None, "latency_ms": 2},
    )
    monkeypatch.setattr(
        health,
        "_database_probe",
        lambda: {
            "connected": True,
            "pdb": "FREEPDB1",
            "db_name": "FREE",
            "version": "23.26.0.0.0",
            "tables": 5,
            "schema": "ORACLEDOCK_DEMO",
            "error": None,
            "latency_ms": 3,
        },
    )
    monkeypatch.setattr(
        health,
        "_disk_usage",
        lambda: {"free_bytes": 50 * 1024**3, "total_bytes": 100 * 1024**3, "free_gb": 50.0},
    )
    monkeypatch.setattr(health, "_backup_inventory", _inventory_with_checksum)
    monkeypatch.setattr(health, "_config_state", _config_ok)

    data = health.snapshot(force=True)

    assert data["overall"] == "pass"
    assert data["summary"]["pass"] == len(data["checks"])
    assert data["environment"]["database_connected"] is True


def test_low_disk_is_a_warning_not_a_pass(monkeypatch) -> None:
    _reset_cache()
    monkeypatch.setattr(
        health.docker_state,
        "engine_probe",
        lambda *args, **kwargs: {
            "available": True,
            "server_version": "27.0.0",
            "error": None,
            "latency_ms": 1,
        },
    )
    monkeypatch.setattr(
        health.docker_state,
        "docker_snapshot",
        lambda *args, **kwargs: {
            "latency_ms": 1,
            "container": {
                "name": "oracledock-oracle",
                "exists": True,
                "status": "running",
                "health": "healthy",
            },
            "volume": {"name": "oracledock_oracle_data", "exists": True},
        },
    )
    monkeypatch.setattr(
        health,
        "_listener_probe",
        lambda: {"open": True, "host": "127.0.0.1", "port": 1521, "error": None, "latency_ms": 1},
    )
    monkeypatch.setattr(
        health,
        "_database_probe",
        lambda: {
            "connected": True,
            "pdb": "FREEPDB1",
            "db_name": "FREE",
            "version": "23.26.0.0.0",
            "tables": 5,
            "schema": "ORACLEDOCK_DEMO",
            "error": None,
            "latency_ms": 1,
        },
    )
    monkeypatch.setattr(
        health,
        "_disk_usage",
        lambda: {"free_bytes": 5 * 1024**3, "total_bytes": 100 * 1024**3, "free_gb": 5.0},
    )
    monkeypatch.setattr(health, "_backup_inventory", _inventory_with_checksum)
    monkeypatch.setattr(health, "_config_state", _config_ok)

    data = health.snapshot(force=True)
    checks = {item["id"]: item for item in data["checks"]}

    assert checks["disk"]["status"] == "warn"
    assert data["overall"] == "warn"


def test_container_failure_is_reported_as_fail() -> None:
    status = health._container_check(
        {"available": True},
        {
            "latency_ms": 1,
            "container": {
                "name": "oracledock-oracle",
                "exists": True,
                "status": "exited",
                "health": "exited",
            },
            "volume": {"name": "oracledock_oracle_data", "exists": True},
        },
    )
    assert status["status"] == "fail"
    assert "not running" in status["detail"]


def test_unavailable_backup_checksum_is_a_warning() -> None:
    status = health._backup_check(
        {
            "directory": "backups",
            "exists": True,
            "dumps": [
                {
                    "name": "oracledock_demo.dmp",
                    "size_bytes": 1024,
                    "modified": "2026-01-01T00:00:00+00:00",
                    "checksum": None,
                    "checksum_verified": None,
                }
            ],
        },
        None,
    )
    assert status["status"] == "warn"
    assert "no SHA-256 sidecar" in status["detail"]


def test_verified_backup_checksum_is_a_pass() -> None:
    status = health._backup_check(_inventory_with_checksum(), None)
    assert status["status"] == "pass"
    assert "matches its sidecar" in status["detail"]


def test_backup_checksum_mismatch_is_a_failure() -> None:
    inventory = _inventory_with_checksum()
    inventory["dumps"][0]["checksum_verified"] = False
    status = health._backup_check(inventory, None)
    assert status["status"] == "fail"
    assert "does not match" in status["detail"]


def test_listener_timeout_is_unknown_not_pass() -> None:
    status = health._listener_check(None, "timed out after 5s")
    assert status["status"] == "unknown"


def test_unpinned_image_is_a_configuration_warning() -> None:
    state = _config_ok()
    state["digest_pinned"] = False
    status = health._config_check(state, None)
    assert status["status"] == "warn"
    assert "pinned image digest" in status["detail"]
