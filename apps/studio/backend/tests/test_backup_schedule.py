from __future__ import annotations

import hashlib
import os
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app import backups, scheduler, store


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "studio.db")
    monkeypatch.setattr(store, "AUDIT_KEY_PATH", tmp_path / "audit_signing_key.pem")
    store.init_db()
    directory = tmp_path / "backups"
    directory.mkdir()
    monkeypatch.setattr(backups, "settings", SimpleNamespace(backups_dir=directory))
    return directory


def _write_dump(directory, name: str, age_minutes: int, sidecar: bool = True) -> str:
    path = directory / name
    content = f"dump:{name}".encode("utf-8")
    path.write_bytes(content)
    if sidecar:
        checksum = hashlib.sha256(content).hexdigest()
        (directory / f"{name}.sha256").write_text(
            f"{checksum}  {name}\n", encoding="utf-8"
        )
    stamp = time.time() - age_minutes * 60
    os.utime(path, (stamp, stamp))
    return name


def test_schedule_defaults_and_updates(isolated) -> None:
    schedule = store.get_backup_schedule()
    assert schedule["enabled"] is False
    assert schedule["interval_hours"] == 24
    assert schedule["retention_keep"] == 5
    assert schedule["next_run_at"] is None

    updated = store.update_backup_schedule(
        enabled=True,
        interval_hours=6,
        retention_keep=3,
        auto_prune=True,
        next_run_at="2026-12-04T12:00:00+00:00",
    )
    assert updated["enabled"] is True
    assert updated["interval_hours"] == 6
    assert updated["retention_keep"] == 3
    assert updated["auto_prune"] is True
    assert updated["next_run_at"] == "2026-12-04T12:00:00+00:00"

    with pytest.raises(ValueError):
        store.update_backup_schedule(unknown=1)


def test_retention_preview_protects_unverified_and_newest(isolated) -> None:
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "middle.dmp", 40)
    _write_dump(isolated, "new.dmp", 30)
    _write_dump(isolated, "unverified.dmp", 10, sidecar=False)

    preview = backups.retention_preview(1)

    assert preview["keep"] == 1
    assert preview["total_dumps"] == 4
    assert preview["verified"] == 3
    assert preview["keep_names"] == ["new.dmp"]
    assert [item["name"] for item in preview["delete"]] == [
        "middle.dmp",
        "old.dmp",
    ]
    assert [item["name"] for item in preview["protected"]] == ["unverified.dmp"]
    assert preview["delete_bytes"] > 0

    with pytest.raises(ValueError):
        backups.retention_preview(0)


def test_retention_apply_deletes_only_verified_old_dumps(isolated) -> None:
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "middle.dmp", 40)
    _write_dump(isolated, "new.dmp", 30)
    _write_dump(isolated, "unverified.dmp", 20, sidecar=False)
    (isolated / "old.log").write_text("datapump log", encoding="utf-8")

    result = backups.retention_apply(1)

    assert sorted(result["deleted"]) == ["middle.dmp", "old.dmp"]
    assert result["deleted_count"] == 2
    assert result["errors"] == []
    assert result["freed_bytes"] > 0
    remaining = sorted(path.name for path in isolated.iterdir())
    assert "new.dmp" in remaining
    assert "unverified.dmp" in remaining
    assert "new.dmp.sha256" in remaining
    assert "old.dmp" not in remaining
    assert "old.dmp.sha256" not in remaining
    assert "old.log" not in remaining
    assert "middle.dmp" not in remaining


def test_retention_never_deletes_the_last_verified_dump(isolated) -> None:
    _write_dump(isolated, "only.dmp", 30)
    _write_dump(isolated, "unverified.dmp", 10, sidecar=False)

    result = backups.retention_apply(1)

    assert result["deleted"] == []
    assert (isolated / "only.dmp").is_file()
    assert (isolated / "unverified.dmp").is_file()


def test_retention_rejects_checksum_mismatch(isolated) -> None:
    _write_dump(isolated, "old.dmp", 50)
    (isolated / "old.dmp").write_bytes(b"tampered")
    _write_dump(isolated, "new.dmp", 30)

    preview = backups.retention_preview(1)
    assert "old.dmp" in [item["name"] for item in preview["protected"]]

    result = backups.retention_apply(1)
    assert result["deleted"] == []
    assert (isolated / "old.dmp").is_file()


def _scheduled_job(status: str = "queued", result: dict | None = None) -> dict:
    job = store.create_job("backup", {"trigger": "schedule"})
    store.update_job(
        job["id"],
        status=status,
        result=result,
        finished_at=store.now() if status != "queued" else None,
    )
    return store.get_job(job["id"]) or job


def test_scheduler_fires_due_backup(isolated, monkeypatch) -> None:
    schedule = store.update_backup_schedule(
        enabled=True,
        interval_hours=2,
        retention_keep=3,
        next_run_at="2026-12-04T10:00:00+00:00",
    )
    assert schedule["enabled"] is True

    created: dict[str, dict] = {}
    calls: list[tuple[str, dict]] = []

    def fake_submit(kind: str, params: dict):
        calls.append((kind, params))
        created["job"] = _scheduled_job()
        return created["job"]

    monkeypatch.setattr(scheduler.jobs.manager, "submit", fake_submit)

    runner = scheduler.BackupScheduler()
    result = runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))

    job = created["job"]
    assert result["action"] == "fired"
    assert calls == [("backup", {"trigger": "schedule"})]
    saved = store.get_backup_schedule()
    assert saved["last_job_id"] == job["id"]
    assert saved["last_status"] == "queued"
    assert saved["next_run_at"] == "2026-12-04T14:00:00+00:00"

    waiting = runner.tick(now=datetime(2026, 12, 4, 12, 5, tzinfo=timezone.utc))
    assert waiting["action"] == "waiting"


def test_scheduler_blocks_retention_after_failed_backup(isolated) -> None:
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "new.dmp", 30)
    job = _scheduled_job(status="failed", result={"summary": "export failed"})
    store.update_backup_schedule(
        enabled=True,
        interval_hours=2,
        retention_keep=1,
        auto_prune=True,
        last_job_id=job["id"],
        last_status="running",
        next_run_at="2026-12-05T10:00:00+00:00",
    )

    runner = scheduler.BackupScheduler()
    runner._pending = job["id"]
    runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))

    saved = store.get_backup_schedule()
    assert saved["last_status"] == "failed"
    assert (isolated / "old.dmp").is_file()
    assert (isolated / "new.dmp").is_file()
    blocked = [
        event
        for event in store.list_audit(limit=20)
        if event["action"] == "backup.retention" and event["status"] == "blocked"
    ]
    assert blocked


def test_scheduler_applies_retention_after_verified_success(isolated) -> None:
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "middle.dmp", 40)
    _write_dump(isolated, "new.dmp", 30)
    job = _scheduled_job(
        status="succeeded",
        result={"summary": "Backup complete", "dump": {"name": "new.dmp"}},
    )
    store.update_backup_schedule(
        enabled=True,
        interval_hours=2,
        retention_keep=1,
        auto_prune=True,
        last_job_id=job["id"],
        last_status="running",
        next_run_at="2026-12-05T10:00:00+00:00",
    )

    runner = scheduler.BackupScheduler()
    runner._pending = job["id"]
    runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))

    saved = store.get_backup_schedule()
    assert saved["last_status"] == "succeeded"
    assert (isolated / "new.dmp").is_file()
    assert not (isolated / "old.dmp").exists()
    assert not (isolated / "middle.dmp").exists()
    applied = [
        event
        for event in store.list_audit(limit=20)
        if event["action"] == "backup.retention" and event["status"] == "succeeded"
    ]
    assert applied


def test_run_now_refuses_when_a_job_is_active(isolated) -> None:
    _scheduled_job(status="running")
    runner = scheduler.BackupScheduler()

    with pytest.raises(scheduler.SchedulerError):
        runner.run_now()
