from __future__ import annotations

import json
from typing import Any

from app import fingerprint


def _reset_cache() -> None:
    fingerprint._CACHE["ts"] = 0.0
    fingerprint._CACHE["data"] = None


def _docker_unavailable() -> dict[str, Any]:
    return {
        "engine_available": False,
        "server_version": None,
        "engine_error": "engine unreachable",
        "compose_version": None,
        "compose_error": "compose unavailable",
    }


def _git_state() -> dict[str, Any]:
    return {
        "available": True,
        "branch": "master",
        "commit": "a" * 40,
        "commit_short": "a" * 12,
        "dirty": True,
        "changed_files": 4,
        "error": None,
    }


def _oracle_offline() -> dict[str, Any]:
    return {
        "connected": False,
        "version": None,
        "pdb": None,
        "db_name": None,
        "schema": "ORACLEDOCK_DEMO",
        "tables": None,
        "error": "offline",
    }


def _init_payload() -> dict[str, Any]:
    return {
        "count": 2,
        "combined_sha256": "b" * 64,
        "modules": [
            {"path": "database/init/sql/01.sql", "bytes": 10, "sha256": "1" * 64},
            {"path": "database/init/sql/02.sql", "bytes": 20, "sha256": "2" * 64},
        ],
        "error": None,
    }


def test_compose_image_is_digest_pinned() -> None:
    image = fingerprint._compose_image()
    assert image["pinned"] is True
    assert image["digest"] is not None
    assert len(image["digest"]) == 64
    assert "@sha256:" in image["reference"]


def test_init_module_hashes_are_sha256() -> None:
    data = fingerprint._init_hashes()
    assert data["count"] >= 5
    assert len(data["combined_sha256"]) == 64
    assert all(len(module["sha256"]) == 64 for module in data["modules"])
    assert all(module["path"].startswith("database/init/") for module in data["modules"])


def test_snapshot_shape_and_redaction(monkeypatch) -> None:
    _reset_cache()
    monkeypatch.setattr(fingerprint, "_docker_versions", _docker_unavailable)
    monkeypatch.setattr(fingerprint, "_git_state", _git_state)
    monkeypatch.setattr(fingerprint, "_oracle_identity", _oracle_offline)
    monkeypatch.setattr(fingerprint, "_init_hashes", _init_payload)
    monkeypatch.setattr(
        fingerprint,
        "_config_state",
        lambda: {
            "env_file": True,
            "env_example": True,
            "compose": True,
            "password_configured": True,
            "loopback_bind": True,
        },
    )

    data = fingerprint.snapshot(force=True)
    text = json.dumps(data)

    assert data["fingerprint_id"]
    assert len(data["fingerprint_id"]) == 16
    assert data["image"]["pinned"] is True
    assert data["docker"]["engine_available"] is False
    assert data["docker"]["container"]["name"] == "oracledock-oracle"
    assert data["git"]["commit_short"] == "a" * 12
    assert data["initialization"]["count"] == 2
    assert data["config"]["password_configured"] is True

    # The fingerprint contract must expose presence flags, never secret names
    # or values from the runtime environment.
    assert "DEMO_SCHEMA_PASSWORD" not in text
    assert "ORACLE_PWD" not in text
    assert set(data["config"]) == {
        "env_file",
        "env_example",
        "compose",
        "password_configured",
        "loopback_bind",
    }
    assert isinstance(data["config"]["password_configured"], bool)


def test_fingerprint_id_is_deterministic() -> None:
    payload = {
        "host": {
            "system": "Windows",
            "release": "11",
            "machine": "AMD64",
            "python": "3.11.9",
        },
        "image": {"digest": "a" * 64},
        "initialization": {"combined_sha256": "b" * 64},
        "git": {"commit": "c" * 40},
        "docker": {"volume": {"name": "oracledock_oracle_data"}},
        "oracle": {"schema": "ORACLEDOCK_DEMO"},
    }
    first = fingerprint._stable_id(payload)
    second = fingerprint._stable_id(json.loads(json.dumps(payload)))
    assert first == second
    assert len(first) == 16
