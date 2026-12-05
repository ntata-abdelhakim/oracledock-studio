from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from app import backups, jobs, store


MIN_INTERVAL_HOURS = 1
MAX_INTERVAL_HOURS = 168
CHECK_SECONDS = 20

BUSY_STATUSES = {"queued", "running"}


class SchedulerError(ValueError):
    pass


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def compute_next_run(interval_hours: int, start: datetime | None = None) -> str:
    hours = max(MIN_INTERVAL_HOURS, min(int(interval_hours), MAX_INTERVAL_HOURS))
    base = start or datetime.now(timezone.utc)
    return (base + timedelta(hours=hours)).isoformat(timespec="seconds")


def _summary(job: dict[str, Any]) -> str:
    result = job.get("result") or {}
    if isinstance(result, dict) and result.get("summary"):
        return str(result["summary"])[:500]
    return str(job.get("error") or job.get("status") or "completed")[:500]


class BackupScheduler:
    """Single background loop that fires the configured backup schedule.

    It never touches Docker, Oracle or the named volume. It only submits the
    existing verified backup job and, after a verified success, may apply the
    configured dump-retention policy.
    """

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._pending: str | None = None
        self._last_error: str | None = None

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._loop, name="studio-backup-scheduler", daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": bool(self._thread and self._thread.is_alive()),
                "pending_job_id": self._pending,
                "last_error": self._last_error,
            }

    def _loop(self) -> None:
        while not self._stop.wait(CHECK_SECONDS):
            try:
                self.tick()
            except Exception as exc:  # keep the loop alive; surface the error
                message = str(exc)[:500]
                if message != self._last_error:
                    self._last_error = message
                    store.add_audit("backup.schedule", "failed", message)

    def _busy(self) -> bool:
        for job in store.list_jobs(limit=20):
            if job["kind"] in {"backup", "restore"} and job["status"] in BUSY_STATUSES:
                return True
        return False

    def _reconcile_pending(self, schedule: dict[str, Any]) -> None:
        if not self._pending:
            last_job = schedule.get("last_job_id")
            if last_job and schedule.get("last_status") in BUSY_STATUSES:
                # Adopt a scheduled run that was in flight when the console restarted.
                self._pending = last_job
            else:
                return
        job = store.get_job(self._pending)
        if job is None:
            self._pending = None
            store.update_backup_schedule(
                last_finished_at=store.now(),
                last_status="missing",
                last_summary="Scheduled job record disappeared",
            )
            return
        if job["status"] in BUSY_STATUSES:
            return

        self._pending = None
        status = job["status"]
        summary = _summary(job)
        store.update_backup_schedule(
            last_finished_at=store.now(),
            last_status=status,
            last_summary=summary,
        )
        store.add_audit("backup.schedule", status, f"{job['id']} · {summary}")

        if status != "succeeded":
            if schedule.get("auto_prune"):
                store.add_audit(
                    "backup.retention",
                    "blocked",
                    f"{job['id']} finished as {status}; retention skipped",
                )
            return

        result = job.get("result") or {}
        dump = result.get("dump") if isinstance(result, dict) else None
        dump_name = dump.get("name") if isinstance(dump, dict) else None
        verified = False
        if dump_name:
            for item in backups.inspect_dumps(create=False)["dumps"]:
                if item["name"] == dump_name:
                    verified = item["checksum_state"] == "verified"
                    break

        if not schedule.get("auto_prune"):
            return
        if not verified:
            store.add_audit(
                "backup.retention",
                "blocked",
                f"{dump_name or job['id']} is not checksum-verified; retention skipped",
            )
            return

        keep = int(schedule.get("retention_keep") or 5)
        preview = backups.retention_preview(keep)
        if not preview["delete"]:
            return
        applied = backups.retention_apply(keep)
        outcome = "succeeded" if not applied["errors"] else "partial"
        store.add_audit(
            "backup.retention",
            outcome,
            f"keep {keep} · deleted {applied['deleted_count']} · "
            f"freed {applied['freed_bytes']} bytes",
        )

    def tick(self, now: datetime | None = None) -> dict[str, Any]:
        with self._lock:
            schedule = store.get_backup_schedule()
            self._reconcile_pending(schedule)
            schedule = store.get_backup_schedule()

            if not schedule["enabled"]:
                return {"action": "idle", "reason": "disabled"}

            current = now or datetime.now(timezone.utc)
            due = parse_ts(schedule["next_run_at"])
            if due is None:
                next_run = compute_next_run(schedule["interval_hours"], current)
                store.update_backup_schedule(next_run_at=next_run)
                return {"action": "scheduled", "next_run_at": next_run}
            if due > current:
                return {
                    "action": "waiting",
                    "next_run_at": schedule["next_run_at"],
                }
            if self._pending or self._busy():
                return {"action": "busy", "next_run_at": schedule["next_run_at"]}

            job = jobs.manager.submit("backup", {"trigger": "schedule"})
            self._pending = job["id"]
            next_run = compute_next_run(schedule["interval_hours"], current)
            store.update_backup_schedule(
                last_job_id=job["id"],
                last_run_at=current.isoformat(timespec="seconds"),
                last_status="queued",
                last_summary="Scheduled backup queued",
                next_run_at=next_run,
            )
            store.add_audit(
                "backup.schedule",
                "fired",
                f"{job['id']} · next {next_run}",
            )
            return {
                "action": "fired",
                "job_id": job["id"],
                "next_run_at": next_run,
            }

    def run_now(self) -> dict[str, Any]:
        """Queue the same backup path on demand, resetting the next interval."""
        with self._lock:
            self._reconcile_pending(store.get_backup_schedule())
            if self._pending or self._busy():
                raise SchedulerError("A backup or restore is already queued or running")

            schedule = store.get_backup_schedule()
            current = datetime.now(timezone.utc)
            job = jobs.manager.submit("backup", {"trigger": "manual"})
            self._pending = job["id"]
            store.update_backup_schedule(
                last_job_id=job["id"],
                last_run_at=current.isoformat(timespec="seconds"),
                last_status="queued",
                last_summary="Manual backup queued",
                next_run_at=(
                    compute_next_run(schedule["interval_hours"], current)
                    if schedule["enabled"]
                    else None
                ),
            )
            store.add_audit("backup.schedule", "manual", job["id"])
            return job


manager = BackupScheduler()
