from __future__ import annotations

import hashlib
import os
import time
from datetime import datetime, timedelta, timezone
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


def _make_schedule(**overrides) -> dict:
    fields = {
        "name": "nightly",
        "kind": "interval",
        "interval_hours": 24,
        "enabled": True,
        "retention_keep": 5,
        "auto_prune": False,
        "catch_up": "run",
    }
    fields.update(overrides)
    return store.create_backup_schedule(fields)


def test_schedule_defaults_and_updates(isolated) -> None:
    assert store.list_backup_schedules() == []

    schedule = _make_schedule(interval_hours=6, retention_keep=3, auto_prune=True)
    assert schedule["name"] == "nightly"
    assert schedule["enabled"] is True
    assert schedule["kind"] == "interval"
    assert schedule["interval_hours"] == 6
    assert schedule["retention_keep"] == 3
    assert schedule["auto_prune"] is True
    assert schedule["days_of_week"] == []
    assert schedule["catch_up"] == "run"
    assert schedule["next_run_at"] is None

    updated = store.update_backup_schedule(
        schedule["id"], enabled=False, next_run_at="2026-12-04T12:00:00+00:00"
    )
    assert updated["enabled"] is False
    assert updated["next_run_at"] == "2026-12-04T12:00:00+00:00"

    with pytest.raises(ValueError):
        store.update_backup_schedule(schedule["id"], unknown=1)

    assert store.delete_backup_schedule(schedule["id"]) is True
    assert store.get_backup_schedule(schedule["id"]) is None
    assert store.delete_backup_schedule(schedule["id"]) is False


def test_validate_schedule_fields() -> None:
    assert scheduler.validate_schedule_fields({"kind": "daily", "run_at": "02:30"}) == {
        "kind": "daily",
        "run_at": "02:30",
    }
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"kind": "hourly"})
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"interval_hours": 0})
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"run_at": "25:00"})
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"days_of_week": [7]})
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"catch_up": "later"})
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"name": "bad/name"})
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"retention_keep": 99})


def test_next_occurrence_interval() -> None:
    schedule = {"kind": "interval", "interval_hours": 6, "next_run_at": None}
    after = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    assert scheduler.next_occurrence(schedule, after) == after + timedelta(hours=6)

    # Anchored phase is preserved: 10:00 + 6h steps -> 16:00 is next after 12:00.
    schedule["next_run_at"] = "2026-12-04T10:00:00+00:00"
    assert scheduler.next_occurrence(schedule, after) == datetime(
        2026, 12, 4, 16, 0, tzinfo=timezone.utc
    )


def test_next_occurrence_daily_and_weekly() -> None:
    # 2026-12-04 is a Friday.
    after = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    daily = {"kind": "daily", "run_at": "02:00", "next_run_at": None}
    assert scheduler.next_occurrence(daily, after) == datetime(
        2026, 12, 5, 2, 0, tzinfo=timezone.utc
    )
    early = datetime(2026, 12, 4, 1, 0, tzinfo=timezone.utc)
    assert scheduler.next_occurrence(daily, early) == datetime(
        2026, 12, 4, 2, 0, tzinfo=timezone.utc
    )

    weekly = {
        "kind": "weekly",
        "run_at": "02:00",
        "days_of_week": [0, 4],  # Mon and Fri
        "next_run_at": None,
    }
    # Friday 12:00 -> next Monday.
    assert scheduler.next_occurrence(weekly, after) == datetime(
        2026, 12, 7, 2, 0, tzinfo=timezone.utc
    )
    # Friday 01:00 -> same Friday 02:00.
    assert scheduler.next_occurrence(weekly, early) == datetime(
        2026, 12, 4, 2, 0, tzinfo=timezone.utc
    )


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


def test_retention_moves_files_to_trash_then_purges(isolated) -> None:
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "new.dmp", 30)
    (isolated / "old.log").write_text("datapump log", encoding="utf-8")

    result = backups.retention_apply(1)

    assert result["deleted"] == ["old.dmp"]
    assert result["trashed_count"] == 1
    assert result["trash_dir"] is not None
    trash = isolated / ".trash"
    trashed = sorted(path.name for path in trash.iterdir())
    assert any(name.endswith("-old.dmp") for name in trashed)
    assert any(name.endswith("-old.dmp.sha256") for name in trashed)
    assert any(name.endswith("-old.log") for name in trashed)
    assert not (isolated / "old.dmp").exists()
    assert (isolated / "new.dmp").is_file()

    # Entries older than the TTL are purged permanently on the next apply.
    old = time.time() - 10 * 86400
    for entry in trash.iterdir():
        os.utime(entry, (old, old))
    backups.retention_apply(1)
    assert list(trash.iterdir()) == []


def test_retention_trash_disabled_deletes_permanently(isolated, monkeypatch) -> None:
    monkeypatch.setattr(
        backups,
        "settings",
        SimpleNamespace(
            backups_dir=isolated,
            backup_trash=False,
            backup_trash_days=7,
        ),
    )
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "new.dmp", 30)

    result = backups.retention_apply(1)

    assert result["deleted"] == ["old.dmp"]
    assert result["trashed_count"] == 0
    assert not (isolated / ".trash").exists() or list((isolated / ".trash").iterdir()) == []
    assert not (isolated / "old.dmp").exists()
    assert not list((isolated / ".trash").glob("*-old.dmp*")) if (isolated / ".trash").exists() else True


def test_replicate_dump_copies_verified_dump_and_sidecar(isolated, monkeypatch, tmp_path) -> None:
    copy_dir = tmp_path / "offsite"
    monkeypatch.setattr(
        backups,
        "settings",
        SimpleNamespace(backups_dir=isolated, backup_copy_dir=str(copy_dir)),
    )
    _write_dump(isolated, "dump.dmp", 10)

    result = backups.replicate_dump("dump.dmp")

    assert result is not None and result["ok"] is True
    assert (copy_dir / "dump.dmp").is_file()
    assert (copy_dir / "dump.dmp.sha256").is_file()
    assert (copy_dir / "dump.dmp.sha256").read_bytes() == (
        isolated / "dump.dmp.sha256"
    ).read_bytes()


def test_replicate_dump_refuses_unverified_source(isolated, monkeypatch, tmp_path) -> None:
    copy_dir = tmp_path / "offsite"
    monkeypatch.setattr(
        backups,
        "settings",
        SimpleNamespace(backups_dir=isolated, backup_copy_dir=str(copy_dir)),
    )
    _write_dump(isolated, "tampered.dmp", 10)
    (isolated / "tampered.dmp").write_bytes(b"changed")

    result = backups.replicate_dump("tampered.dmp")

    assert result is not None and result["ok"] is False
    assert not (copy_dir / "tampered.dmp").exists()


def test_replicate_dump_disabled_without_copy_dir(isolated) -> None:
    _write_dump(isolated, "dump.dmp", 10)
    assert backups.replicate_dump("dump.dmp") is None


def _scheduled_job(status: str = "queued", result: dict | None = None) -> dict:
    job = store.create_job("backup", {"trigger": "schedule"})
    store.update_job(
        job["id"],
        status=status,
        result=result,
        finished_at=store.now() if status != "queued" else None,
    )
    return store.get_job(job["id"]) or job


def _enable(schedule: dict, **fields) -> dict:
    payload = {"enabled": True, "next_run_at": "2026-12-04T10:00:00+00:00"}
    payload.update(fields)
    return store.update_backup_schedule(schedule["id"], **payload) or schedule


def test_scheduler_fires_due_backup(isolated, monkeypatch) -> None:
    schedule = _make_schedule(interval_hours=2)
    _enable(schedule)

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
    assert result["schedule"] == "nightly"
    assert calls == [
        (
            "backup",
            {"trigger": "schedule", "schedule_id": schedule["id"], "schedule": "nightly"},
        )
    ]
    saved = store.get_backup_schedule(schedule["id"])
    assert saved["last_job_id"] == job["id"]
    assert saved["last_status"] == "queued"
    assert saved["next_run_at"] == "2026-12-04T14:00:00+00:00"

    waiting = runner.tick(now=datetime(2026, 12, 4, 12, 5, tzinfo=timezone.utc))
    assert waiting["action"] == "idle"


def test_scheduler_second_schedule_waits_while_busy(isolated, monkeypatch) -> None:
    first = _enable(_make_schedule(name="first", interval_hours=2))
    second = _enable(_make_schedule(name="second", interval_hours=2))

    def fake_submit(kind: str, params: dict):
        return _scheduled_job()

    monkeypatch.setattr(scheduler.jobs.manager, "submit", fake_submit)

    runner = scheduler.BackupScheduler()
    first_result = runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
    assert first_result["action"] == "fired"
    assert first_result["schedule"] == "first"

    second_result = runner.tick(now=datetime(2026, 12, 4, 12, 1, tzinfo=timezone.utc))
    assert second_result["action"] == "busy"


def test_scheduler_catch_up_skip_policy(isolated, monkeypatch) -> None:
    schedule = _make_schedule(interval_hours=24, catch_up="skip")
    _enable(schedule, next_run_at="2026-12-01T10:00:00+00:00")

    monkeypatch.setattr(
        scheduler.jobs.manager,
        "submit",
        lambda kind, params: _scheduled_job(),
    )

    runner = scheduler.BackupScheduler()
    # Overdue by ~3 days > 24h period: skip to the next future occurrence.
    result = runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
    assert result["action"] == "idle"

    saved = store.get_backup_schedule(schedule["id"])
    nxt = scheduler.parse_ts(saved["next_run_at"])
    assert nxt is not None and nxt > datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    skipped = [
        event
        for event in store.list_audit(limit=20)
        if event["action"] == "backup.schedule" and event["status"] == "skipped"
    ]
    assert skipped


def test_scheduler_catch_up_run_policy_fires_when_overdue(isolated, monkeypatch) -> None:
    schedule = _make_schedule(interval_hours=24, catch_up="run")
    _enable(schedule, next_run_at="2026-12-04T10:00:00+00:00")

    monkeypatch.setattr(
        scheduler.jobs.manager,
        "submit",
        lambda kind, params: _scheduled_job(),
    )

    runner = scheduler.BackupScheduler()
    result = runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
    assert result["action"] == "fired"


def test_scheduler_skip_next_advances_occurrence(isolated) -> None:
    schedule = _make_schedule(kind="daily", run_at="02:00")
    _enable(schedule, next_run_at="2026-12-05T02:00:00+00:00")

    runner = scheduler.BackupScheduler()
    updated = runner.skip_next(schedule["id"])

    assert updated["next_run_at"] == "2026-12-06T02:00:00+00:00"


def test_scheduler_lock_is_exclusive(isolated) -> None:
    assert store.acquire_scheduler_lock("owner-a", ttl_seconds=90) is True
    # A second owner cannot take the lock while it is valid.
    assert store.acquire_scheduler_lock("owner-b", ttl_seconds=90) is False
    # The same owner refreshes it.
    assert store.acquire_scheduler_lock("owner-a", ttl_seconds=90) is True
    store.release_scheduler_lock("owner-a")
    assert store.acquire_scheduler_lock("owner-b", ttl_seconds=90) is True
    store.release_scheduler_lock("owner-b")


def test_scheduler_tick_respects_foreign_lock(isolated) -> None:
    _enable(_make_schedule())
    store.acquire_scheduler_lock("other-process", ttl_seconds=90)

    runner = scheduler.BackupScheduler()
    result = runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))

    assert result["action"] == "locked"
    assert runner._lock_contended is True
    store.release_scheduler_lock("other-process")


def test_scheduler_blocks_retention_after_failed_backup(isolated) -> None:
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "new.dmp", 30)
    job = _scheduled_job(status="failed", result={"summary": "export failed"})
    schedule = _make_schedule(retention_keep=1, auto_prune=True)
    store.update_backup_schedule(
        schedule["id"],
        last_job_id=job["id"],
        last_status="running",
        next_run_at="2026-12-05T10:00:00+00:00",
    )

    runner = scheduler.BackupScheduler()
    runner._pending[job["id"]] = schedule["id"]
    runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))

    saved = store.get_backup_schedule(schedule["id"])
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
    schedule = _make_schedule(retention_keep=1, auto_prune=True)
    store.update_backup_schedule(
        schedule["id"],
        last_job_id=job["id"],
        last_status="running",
        next_run_at="2026-12-05T10:00:00+00:00",
    )

    runner = scheduler.BackupScheduler()
    runner._pending[job["id"]] = schedule["id"]
    runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))

    saved = store.get_backup_schedule(schedule["id"])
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
    schedule = _make_schedule()
    runner = scheduler.BackupScheduler()

    with pytest.raises(scheduler.SchedulerError):
        runner.run_now(schedule["id"])


def test_scheduler_adopts_in_flight_job_after_restart(
    isolated, monkeypatch
) -> None:
    """A fresh scheduler (post-restart state) adopts a queued scheduled run."""
    schedule = _make_schedule(interval_hours=2)
    _enable(schedule)

    monkeypatch.setattr(
        scheduler.jobs.manager,
        "submit",
        lambda kind, params: _scheduled_job(),
    )

    first = scheduler.BackupScheduler()
    fired = first.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
    assert fired["action"] == "fired"
    job_id = fired["job_id"]
    first.stop()  # clean shutdown releases the scheduler lock

    # A new BackupScheduler has empty pending state, like a restarted console.
    restarted = scheduler.BackupScheduler()
    adopted = restarted.tick(now=datetime(2026, 12, 4, 12, 1, tzinfo=timezone.utc))
    assert adopted["action"] == "idle"
    assert restarted._pending == {job_id: schedule["id"]}

    # When the job finishes, the restarted scheduler reconciles last-run state.
    store.update_job(
        job_id,
        status="succeeded",
        result={"summary": "Backup complete"},
        finished_at=store.now(),
    )
    restarted.tick(now=datetime(2026, 12, 4, 12, 2, tzinfo=timezone.utc))

    saved = store.get_backup_schedule(schedule["id"])
    assert saved["last_status"] == "succeeded"
    assert restarted._pending == {}


def test_run_now_triggers_auto_prune_after_verified_backup(
    isolated, monkeypatch
) -> None:
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "new.dmp", 30)
    schedule = _make_schedule(retention_keep=1, auto_prune=True)
    store.update_backup_schedule(
        schedule["id"], next_run_at="2026-12-10T00:00:00+00:00"
    )

    monkeypatch.setattr(
        scheduler.jobs.manager,
        "submit",
        lambda kind, params: _scheduled_job(),
    )

    runner = scheduler.BackupScheduler()
    job = runner.run_now(schedule["id"])

    store.update_job(
        job["id"],
        status="succeeded",
        result={"summary": "Backup complete", "dump": {"name": "new.dmp"}},
        finished_at=store.now(),
    )
    runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))

    saved = store.get_backup_schedule(schedule["id"])
    assert saved["last_status"] == "succeeded"
    assert (isolated / "new.dmp").is_file()
    assert not (isolated / "old.dmp").exists()
    applied = [
        event
        for event in store.list_audit(limit=20)
        if event["action"] == "backup.retention" and event["status"] == "succeeded"
    ]
    assert applied


def test_disk_guard_reports_status_and_blocks_when_low(isolated, monkeypatch) -> None:
    guard = backups.disk_guard()
    assert guard["ok"] is True
    assert guard["free_gb"] is not None and guard["free_gb"] >= 0

    monkeypatch.setattr(
        backups,
        "settings",
        SimpleNamespace(backups_dir=isolated, backup_min_free_gb=10**9),
    )
    blocked = backups.disk_guard()
    assert blocked["ok"] is False
    with pytest.raises(ValueError, match="Insufficient disk space"):
        backups.ensure_backup_disk_space()


def test_scheduler_disk_guard_blocks_and_audits_once(isolated, monkeypatch) -> None:
    schedule = _make_schedule(interval_hours=2)
    _enable(schedule)
    monkeypatch.setattr(
        backups,
        "settings",
        SimpleNamespace(backups_dir=isolated, backup_min_free_gb=10**9),
    )

    runner = scheduler.BackupScheduler()
    first = runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
    assert first["action"] == "disk-blocked"
    assert store.list_jobs(limit=5) == []

    def blocked_events() -> list[dict]:
        return [
            event
            for event in store.list_audit(limit=20)
            if event["action"] == "backup.schedule" and event["status"] == "blocked"
        ]

    assert len(blocked_events()) == 1
    # A repeated tick does not spam the audit trail.
    runner.tick(now=datetime(2026, 12, 4, 12, 1, tzinfo=timezone.utc))
    assert len(blocked_events()) == 1

    # Once space is available again the same due schedule fires normally.
    monkeypatch.setattr(
        backups, "settings", SimpleNamespace(backups_dir=isolated)
    )
    monkeypatch.setattr(
        scheduler.jobs.manager,
        "submit",
        lambda kind, params: _scheduled_job(),
    )
    fired = runner.tick(now=datetime(2026, 12, 4, 12, 2, tzinfo=timezone.utc))
    assert fired["action"] == "fired"


def _write_restore_log(directory, name: str, age_minutes: int) -> None:
    path = directory / name
    path.write_text(f"restore log {name}\n", encoding="utf-8")
    manifest = directory / name.replace(".log", ".manifest.json")
    manifest.write_text('{"ok": true}', encoding="utf-8")
    stamp = time.time() - age_minutes * 60
    os.utime(path, (stamp, stamp))
    os.utime(manifest, (stamp, stamp))


def _finished_job(created_at: str | None = None, status: str = "succeeded") -> str:
    job = store.create_job("backup", {"trigger": "test"})
    fields: dict = {
        "status": status,
        "finished_at": store.now() if status not in {"queued", "running"} else None,
    }
    if created_at:
        fields["created_at"] = created_at
    store.update_job(job["id"], **fields)
    return job["id"]


def test_retention_history_keep_prunes_restore_logs_and_jobs(isolated) -> None:
    _write_restore_log(isolated, "restore_old.log", 60)
    _write_restore_log(isolated, "restore_new.log", 10)
    old_job = _finished_job(created_at="2026-01-01T00:00:00+00:00")
    mid_job = _finished_job(created_at="2026-01-02T00:00:00+00:00")
    new_job = _finished_job(created_at="2026-01-03T00:00:00+00:00")
    running = store.create_job("backup", {"trigger": "test"})
    store.update_job(running["id"], status="running", started_at=store.now())

    preview = backups.retention_preview(5, history_keep=1)
    history = preview["history"]
    assert history["restore_logs"]["total"] == 2
    assert [item["name"] for item in history["restore_logs"]["delete"]] == [
        "restore_old.log"
    ]
    assert history["jobs"]["finished"] == 3
    assert history["jobs"]["delete_count"] == 2

    result = backups.retention_apply(5, history_keep=1)
    assert result["history"]["restore_logs_deleted"] == ["restore_old.log"]
    assert result["history"]["jobs_deleted"] == 2
    assert (isolated / "restore_new.log").is_file()
    assert (isolated / "restore_new.manifest.json").is_file()
    assert not (isolated / "restore_old.log").exists()
    assert not (isolated / "restore_old.manifest.json").exists()
    assert store.get_job(old_job) is None
    assert store.get_job(mid_job) is None
    assert store.get_job(new_job) is not None
    assert store.get_job(running["id"]) is not None
    assert store.finished_jobs_count() == 1


def test_history_keep_validation(isolated) -> None:
    assert backups.normalise_history_keep(None) is None
    assert backups.normalise_history_keep("") is None
    assert backups.normalise_history_keep(25) == 25
    for bad in (0, 501, "x"):
        with pytest.raises(ValueError):
            backups.normalise_history_keep(bad)

    assert scheduler.validate_schedule_fields({"history_keep": 25}) == {
        "history_keep": 25
    }
    assert scheduler.validate_schedule_fields({"history_keep": None}) == {
        "history_keep": None
    }
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"history_keep": 0})
    with pytest.raises(scheduler.SchedulerError):
        scheduler.validate_schedule_fields({"history_keep": 999})

    schedule = _make_schedule(history_keep=25)
    assert schedule["history_keep"] == 25
    cleared = store.update_backup_schedule(schedule["id"], history_keep=None)
    assert cleared is not None and cleared["history_keep"] is None


def test_scheduler_auto_prune_covers_history(isolated, monkeypatch) -> None:
    _write_dump(isolated, "old.dmp", 50)
    _write_dump(isolated, "new.dmp", 30)
    _write_restore_log(isolated, "restore_old.log", 60)
    _write_restore_log(isolated, "restore_new.log", 10)
    old_job = _finished_job(created_at="2026-01-01T00:00:00+00:00")
    _finished_job(created_at="2026-01-02T00:00:00+00:00")
    job = _scheduled_job(
        status="succeeded",
        result={"summary": "Backup complete", "dump": {"name": "new.dmp"}},
    )
    schedule = _make_schedule(
        retention_keep=1, history_keep=1, auto_prune=True
    )
    store.update_backup_schedule(
        schedule["id"],
        last_job_id=job["id"],
        last_status="running",
        next_run_at="2026-12-05T10:00:00+00:00",
    )

    runner = scheduler.BackupScheduler()
    runner._pending[job["id"]] = schedule["id"]
    runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))

    assert not (isolated / "old.dmp").exists()
    assert not (isolated / "restore_old.log").exists()
    assert store.get_job(old_job) is None
    assert store.get_job(job["id"]) is not None
    assert store.finished_jobs_count() == 1


def test_scheduler_lock_contended_across_real_processes(isolated, tmp_path) -> None:
    """A second OS process holding the SQLite lock blocks this scheduler's tick."""
    import subprocess
    import sys
    import textwrap
    from pathlib import Path

    backend_dir = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "studio.db"
    script = textwrap.dedent(
        f"""
        import sys, time
        from pathlib import Path
        sys.path.insert(0, {str(backend_dir)!r})
        from app import store
        store.DB_PATH = Path({str(db_path)!r})
        assert store.acquire_scheduler_lock("other-process", ttl_seconds=60)
        print("LOCKED", flush=True)
        time.sleep(3)
        store.release_scheduler_lock("other-process")
        """
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    runner = scheduler.BackupScheduler()
    try:
        line = proc.stdout.readline().strip() if proc.stdout else ""
        assert line == "LOCKED", proc.stderr.read() if proc.stderr else ""
        result = runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
        assert result["action"] == "locked"
    finally:
        proc.wait(timeout=20)

    # Once the other process releases, this scheduler can take the lock again.
    result = runner.tick(now=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))
    assert result["action"] != "locked"


def test_run_now_keeps_schedule_cadence(isolated, monkeypatch) -> None:
    schedule = _make_schedule(interval_hours=24)
    store.update_backup_schedule(
        schedule["id"], next_run_at="2026-12-10T00:00:00+00:00"
    )
    monkeypatch.setattr(
        scheduler.jobs.manager,
        "submit",
        lambda kind, params: _scheduled_job(),
    )

    runner = scheduler.BackupScheduler()
    job = runner.run_now(schedule["id"])

    saved = store.get_backup_schedule(schedule["id"])
    assert saved["last_job_id"] == job["id"]
    assert saved["last_status"] == "queued"
    # The schedule's own next run is untouched by a manual run.
    assert saved["next_run_at"] == "2026-12-10T00:00:00+00:00"
