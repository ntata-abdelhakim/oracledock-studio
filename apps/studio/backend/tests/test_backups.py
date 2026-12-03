from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

from app import backups


def _settings(tmp_path):
    return SimpleNamespace(backups_dir=tmp_path, schema="ORACLEDOCK_DEMO")


def _write_dump(tmp_path, name: str = "oracledock_demo.dmp", payload: bytes = b"dump-data"):
    path = tmp_path / name
    path.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    return path, digest


def test_verified_checksum_is_reported(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(backups, "settings", _settings(tmp_path))
    backups._CHECKSUM_CACHE.clear()
    path, digest = _write_dump(tmp_path)
    (tmp_path / f"{path.name}.sha256").write_text(
        f"{digest}  {path.name}\n", encoding="utf-8"
    )

    dump = backups.list_dumps()[0]

    assert dump["checksum"] == digest
    assert dump["checksum_verified"] is True
    assert dump["checksum_state"] == "verified"


def test_mismatched_checksum_is_reported(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(backups, "settings", _settings(tmp_path))
    backups._CHECKSUM_CACHE.clear()
    path, _ = _write_dump(tmp_path)
    (tmp_path / f"{path.name}.sha256").write_text("0" * 64, encoding="utf-8")

    dump = backups.list_dumps()[0]

    assert dump["checksum_verified"] is False
    assert dump["checksum_state"] == "mismatch"


def test_missing_sidecar_is_reported(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(backups, "settings", _settings(tmp_path))
    backups._CHECKSUM_CACHE.clear()
    _write_dump(tmp_path)

    dump = backups.list_dumps()[0]

    assert dump["checksum"] is None
    assert dump["checksum_verified"] is None
    assert dump["checksum_state"] == "missing"


def test_inspect_is_read_only_and_list_creates_directory(monkeypatch, tmp_path) -> None:
    directory = tmp_path / "missing-backups"
    monkeypatch.setattr(backups, "settings", _settings(directory))

    inspected = backups.inspect_dumps(create=False)
    assert inspected["exists"] is False
    assert directory.exists() is False

    assert backups.list_dumps() == []
    assert directory.exists() is True


def test_checksum_verification_is_cached(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(backups, "settings", _settings(tmp_path))
    backups._CHECKSUM_CACHE.clear()
    path, digest = _write_dump(tmp_path)
    (tmp_path / f"{path.name}.sha256").write_text(digest, encoding="utf-8")
    calls: list[str] = []

    def fake_hash(target):
        calls.append(str(target))
        return digest

    monkeypatch.setattr(backups, "sha256_file", fake_hash)

    assert backups.list_dumps()[0]["checksum_verified"] is True
    assert backups.list_dumps()[0]["checksum_verified"] is True
    assert len(calls) == 1


def _write_restore_log(tmp_path, name: str = "restore_oracledock_demo_restore_20260101T000000Z.log"):
    path = tmp_path / name
    path.write_text(
        """
Processing object type SCHEMA_EXPORT/TABLE/TABLE_DATA
. . imported "ORACLEDOCK_DEMO_RESTORE"."DEPARTMENTS"       6.7 KB       5 rows
. . imported "ORACLEDOCK_DEMO_RESTORE"."EMPLOYEES"         9.8 KB      12 rows
Job "SYSTEM"."SYS_IMPORT_SCHEMA_01" successfully completed at Thu Jan 1 00:02:00 2026
""".strip(),
        encoding="utf-8",
    )
    return path


def test_restore_log_derives_per_table_proof(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(backups, "settings", _settings(tmp_path))
    _write_restore_log(tmp_path)

    entry = backups.restore_logs()[0]

    assert entry["ok"] is True
    assert entry["manifest"] is not None
    assert entry["manifest"]["derived_from"] == "datapump-log"
    assert entry["manifest"]["target"] == "ORACLEDOCK_DEMO_RESTORE"
    assert [table["name"] for table in entry["manifest"]["tables"]] == [
        "DEPARTMENTS",
        "EMPLOYEES",
    ]
    assert entry["manifest"]["target_rows"] == 17


def test_restore_manifest_file_overrides_datapump_log(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(backups, "settings", _settings(tmp_path))
    log = _write_restore_log(tmp_path)
    manifest = {
        "format": "oracledock-restore-manifest/1",
        "ok": False,
        "source": "ORACLEDOCK_DEMO",
        "target": "ORACLEDOCK_DEMO_RESTORE",
        "target_tables": 2,
        "verified_tables": 2,
        "target_rows": 17,
        "missing_tables": [],
        "row_mismatches": ["EMPLOYEES"],
        "extra_tables": [],
        "tables": [],
        "error": "row count mismatch: EMPLOYEES",
    }
    log.with_suffix(".manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    entry = backups.restore_logs()[0]

    assert entry["ok"] is False
    assert entry["manifest"]["row_mismatches"] == ["EMPLOYEES"]
    assert entry["summary"] == "row count mismatch: EMPLOYEES"


def test_log_tail_rejects_non_restore_names(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(backups, "settings", _settings(tmp_path))
    try:
        backups.log_tail("../../secret.log")
    except ValueError:
        pass
    else:  # pragma: no cover - explicit failure path
        raise AssertionError("log_tail accepted a path traversal name")
