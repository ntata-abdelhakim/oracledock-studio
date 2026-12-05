from __future__ import annotations

import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app import backups, jobs, store


MIN_INTERVAL_HOURS = 1
MAX_INTERVAL_HOURS = 168
CHECK_SECONDS = 20
LOCK_TTL_SECONDS = 90

SCHEDULE_KINDS = {"interval", "daily", "weekly"}
CATCH_UP_MODES = {"run", "skip"}
WEEKDAYS = set(range(7))  # Monday=0 .. Sunday=6, matching datetime.weekday()

BUSY_STATUSES = {"queued", "running"}

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}$")
_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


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


def iso_utc(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def validate_run_at(value: Any) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not _HHMM_RE.match(value):
        raise SchedulerError("run_at must be HH:MM in 24-hour UTC time")
    return value


def validate_name(value: Any) -> str:
    if not isinstance(value, str) or not _NAME_RE.match(value.strip()):
        raise SchedulerError(
            "Schedule name must be 1-64 chars: letters, digits, space, _ . -"
        )
    return value.strip()


def validate_schedule_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalise a schedule create/update payload."""
    cleaned: dict[str, Any] = {}
    for key, value in fields.items():
        if key == "name":
            cleaned[key] = validate_name(value)
        elif key == "kind":
            if value not in SCHEDULE_KINDS:
                raise SchedulerError(f"kind must be one of {sorted(SCHEDULE_KINDS)}")
            cleaned[key] = value
        elif key == "interval_hours":
            try:
                hours = int(value)
            except (TypeError, ValueError):
                raise SchedulerError("interval_hours must be an integer")
            if hours < MIN_INTERVAL_HOURS or hours > MAX_INTERVAL_HOURS:
                raise SchedulerError(
                    f"interval_hours must be between {MIN_INTERVAL_HOURS} "
                    f"and {MAX_INTERVAL_HOURS}"
                )
            cleaned[key] = hours
        elif key == "run_at":
            cleaned[key] = validate_run_at(value)
        elif key == "days_of_week":
            if value is None or value == "" or value == []:
                cleaned[key] = []
            else:
                try:
                    days = sorted({int(day) for day in value})
                except (TypeError, ValueError):
                    raise SchedulerError("days_of_week must be a list of 0-6")
                if not days or any(day not in WEEKDAYS for day in days):
                    raise SchedulerError("days_of_week must be weekdays 0 (Mon) - 6 (Sun)")
                cleaned[key] = days
        elif key == "enabled" or key == "auto_prune":
            cleaned[key] = bool(value)
        elif key == "retention_keep":
            try:
                keep = int(value)
            except (TypeError, ValueError):
                raise SchedulerError("retention_keep must be an integer")
            if keep < backups.MIN_RETENTION or keep > backups.MAX_RETENTION:
                raise SchedulerError(
                    f"retention_keep must be between {backups.MIN_RETENTION} "
                    f"and {backups.MAX_RETENTION}"
                )
            cleaned[key] = keep
        elif key == "history_keep":
            try:
                cleaned[key] = backups.normalise_history_keep(value)
            except ValueError as exc:
                raise SchedulerError(str(exc))
        elif key == "catch_up":
            if value not in CATCH_UP_MODES:
                raise SchedulerError(f"catch_up must be one of {sorted(CATCH_UP_MODES)}")
            cleaned[key] = value
        elif key == "next_run_at":
            parsed = parse_ts(value)
            if parsed is None:
                raise SchedulerError("next_run_at must be an ISO-8601 timestamp")
            cleaned[key] = iso_utc(parsed)
        else:
            raise SchedulerError(f"Unknown schedule field {key!r}")

    kind = cleaned.get("kind")
    if kind == "interval" and "interval_hours" in cleaned:
        pass
    if kind in {"daily", "weekly"} and "run_at" in cleaned and cleaned["run_at"] is None:
        raise SchedulerError("run_at is required for daily and weekly schedules")
    if kind == "weekly" and "days_of_week" in cleaned and not cleaned["days_of_week"]:
        raise SchedulerError("days_of_week is required for weekly schedules")
    return cleaned


def effective_kind(schedule: dict[str, Any]) -> str:
    kind = schedule.get("kind") or "interval"
    return kind if kind in SCHEDULE_KINDS else "interval"


def period_delta(schedule: dict[str, Any]) -> timedelta:
    kind = effective_kind(schedule)
    if kind == "daily":
        return timedelta(days=1)
    if kind == "weekly":
        return timedelta(days=7)
    return timedelta(hours=int(schedule.get("interval_hours") or 24))


def next_occurrence(
    schedule: dict[str, Any], after: datetime | None = None
) -> datetime | None:
    """First scheduled occurrence strictly after `after` (default: now, UTC)."""
    base = after or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    base = base.astimezone(timezone.utc)
    kind = effective_kind(schedule)

    if kind == "interval":
        hours = max(
            MIN_INTERVAL_HOURS,
            min(int(schedule.get("interval_hours") or 24), MAX_INTERVAL_HOURS),
        )
        candidate = parse_ts(schedule.get("next_run_at"))
        if candidate is None or candidate <= base - timedelta(hours=hours * 400):
            candidate = base + timedelta(hours=hours)
        step = timedelta(hours=hours)
        for _ in range(4000):
            if candidate > base:
                return candidate
            candidate += step
        return None

    run_at = schedule.get("run_at") or "02:00"
    try:
        hour, minute = (int(part) for part in run_at.split(":"))
    except (ValueError, AttributeError):
        hour, minute = 2, 0

    if kind == "daily":
        candidate = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= base:
            candidate += timedelta(days=1)
        return candidate

    # weekly: first matching weekday strictly after base
    days = set(schedule.get("days_of_week") or [])
    if not days:
        return None
    for offset in range(0, 14):
        day = base.date() + timedelta(days=offset)
        if day.weekday() not in days:
            continue
        candidate = datetime(
            day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc
        )
        if candidate > base:
            return candidate
    return None


def _summary(job: dict[str, Any]) -> str:
    result = job.get("result") or {}
    if isinstance(result, dict) and result.get("summary"):
        return str(result["summary"])[:500]
    return str(job.get("error") or job.get("status") or "completed")[:500]


class BackupScheduler:
    """Single background loop that fires configured backup schedules.

    It never touches Docker, Oracle or the named volume. It only submits the
    existing verified backup job and, after a verified success, may apply the
    schedule's configured dump-retention policy. A SQLite-backed lock keeps a
    second console process from running a competing scheduler.
    """

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._owner = uuid.uuid4().hex[:12]
        self._pending: dict[str, int] = {}  # job_id -> schedule_id
        self._disk_blocked: set[int] = set()  # schedule ids already audited as blocked
        self._last_error: str | None = None
        self._lock_contended = False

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
        store.release_scheduler_lock(self._owner)

    def status(self) -> dict[str, Any]:
        with self._lock:
            pending = []
            for job_id, schedule_id in self._pending.items():
                schedule = store.get_backup_schedule(schedule_id)
                pending.append(
                    {
                        "job_id": job_id,
                        "schedule_id": schedule_id,
                        "schedule": schedule["name"] if schedule else "?",
                    }
                )
            return {
                "running": bool(self._thread and self._thread.is_alive()),
                "pending_jobs": pending,
                "pending_job_id": pending[0]["job_id"] if pending else None,
                "lock_contended": self._lock_contended,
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

    def _reconcile(self, schedule: dict[str, Any]) -> None:
        # Adopt a scheduled run that was in flight when the console restarted.
        if schedule["id"] not in {sid for sid in self._pending.values()}:
            last_job = schedule.get("last_job_id")
            if last_job and schedule.get("last_status") in BUSY_STATUSES:
                self._pending[last_job] = schedule["id"]
            else:
                return
        for job_id, schedule_id in list(self._pending.items()):
            if schedule_id != schedule["id"]:
                continue
            job = store.get_job(job_id)
            if job is None:
                del self._pending[job_id]
                store.update_backup_schedule(
                    schedule["id"],
                    last_finished_at=store.now(),
                    last_status="missing",
                    last_summary="Scheduled job record disappeared",
                )
                continue
            if job["status"] in BUSY_STATUSES:
                continue
            del self._pending[job_id]
            status = job["status"]
            summary = _summary(job)
            store.update_backup_schedule(
                schedule["id"],
                last_finished_at=store.now(),
                last_status=status,
                last_summary=summary,
            )
            store.add_audit(
                "backup.schedule",
                status,
                f"{schedule['name']} · {job['id']} · {summary}",
            )
            self._maybe_prune(schedule, job, status)

    def _maybe_prune(
        self, schedule: dict[str, Any], job: dict[str, Any], status: str
    ) -> None:
        if not schedule.get("auto_prune"):
            return
        if status != "succeeded":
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

        if not verified:
            store.add_audit(
                "backup.retention",
                "blocked",
                f"{dump_name or job['id']} is not checksum-verified; retention skipped",
            )
            return

        keep = int(schedule.get("retention_keep") or 5)
        history_keep = schedule.get("history_keep")
        preview = backups.retention_preview(keep, history_keep)
        history_plan = preview.get("history")
        history_pending = bool(history_plan) and bool(
            history_plan["restore_logs"]["delete"]
            or history_plan["jobs"]["delete_count"]
        )
        if not preview["delete"] and not history_pending:
            return
        applied = backups.retention_apply(keep, history_keep)
        outcome = "succeeded" if not applied["errors"] else "partial"
        history_note = ""
        if applied.get("history"):
            history_note = (
                f" · history: {applied['history']['restore_logs_deleted_count']} "
                f"logs, {applied['history']['jobs_deleted']} jobs"
            )
        store.add_audit(
            "backup.retention",
            outcome,
            f"{schedule['name']} · keep {keep} · deleted {applied['deleted_count']} · "
            f"freed {applied['freed_bytes']} bytes{history_note}",
        )

    def tick(self, now: datetime | None = None) -> dict[str, Any]:
        with self._lock:
            if not store.acquire_scheduler_lock(self._owner, LOCK_TTL_SECONDS):
                self._lock_contended = True
                return {"action": "locked", "reason": "another scheduler holds the lock"}
            self._lock_contended = False

            schedules = store.list_backup_schedules()
            for schedule in schedules:
                self._reconcile(schedule)
            schedules = store.list_backup_schedules()

            current = now or datetime.now(timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            current = current.astimezone(timezone.utc)

            for schedule in schedules:
                if not schedule["enabled"]:
                    continue
                due = parse_ts(schedule["next_run_at"])
                if due is None:
                    nxt = next_occurrence(schedule, current)
                    if nxt is not None:
                        store.update_backup_schedule(
                            schedule["id"], next_run_at=iso_utc(nxt)
                        )
                    continue
                if due > current:
                    continue

                # Due now. Catch-up policy decides whether an overdue run fires.
                overdue = current - due
                if schedule.get("catch_up") == "skip" and overdue > period_delta(
                    schedule
                ):
                    nxt = next_occurrence(schedule, current)
                    store.update_backup_schedule(
                        schedule["id"],
                        next_run_at=iso_utc(nxt) if nxt else None,
                    )
                    store.add_audit(
                        "backup.schedule",
                        "skipped",
                        f"{schedule['name']} · missed run at {iso_utc(due)} skipped "
                        f"(overdue {overdue})",
                    )
                    continue

                if self._pending or self._busy():
                    return {
                        "action": "busy",
                        "schedule": schedule["name"],
                        "next_run_at": schedule["next_run_at"],
                    }

                try:
                    backups.ensure_backup_disk_space()
                except ValueError as exc:
                    detail = str(exc)
                    if schedule["id"] not in self._disk_blocked:
                        self._disk_blocked.add(schedule["id"])
                        store.add_audit(
                            "backup.schedule",
                            "blocked",
                            f"{schedule['name']} · {detail}",
                        )
                    return {
                        "action": "disk-blocked",
                        "schedule": schedule["name"],
                        "detail": detail,
                    }
                self._disk_blocked.discard(schedule["id"])

                job = jobs.manager.submit(
                    "backup",
                    {
                        "trigger": "schedule",
                        "schedule_id": schedule["id"],
                        "schedule": schedule["name"],
                    },
                )
                self._pending[job["id"]] = schedule["id"]
                nxt = next_occurrence(schedule, current)
                store.update_backup_schedule(
                    schedule["id"],
                    last_job_id=job["id"],
                    last_run_at=iso_utc(current),
                    last_status="queued",
                    last_summary="Scheduled backup queued",
                    next_run_at=iso_utc(nxt) if nxt else None,
                )
                store.add_audit(
                    "backup.schedule",
                    "fired",
                    f"{schedule['name']} · {job['id']} · next "
                    f"{iso_utc(nxt) if nxt else 'never'}",
                )
                return {
                    "action": "fired",
                    "schedule": schedule["name"],
                    "job_id": job["id"],
                    "next_run_at": iso_utc(nxt) if nxt else None,
                }

            return {"action": "idle"}

    def run_now(self, schedule_id: int) -> dict[str, Any]:
        """Queue the same backup path on demand without moving the schedule."""
        with self._lock:
            if self._pending or self._busy():
                raise SchedulerError(
                    "A backup or restore is already queued or running"
                )
            schedule = store.get_backup_schedule(schedule_id)
            if schedule is None:
                raise SchedulerError("Unknown schedule")

            current = datetime.now(timezone.utc)
            job = jobs.manager.submit(
                "backup",
                {
                    "trigger": "manual",
                    "schedule_id": schedule["id"],
                    "schedule": schedule["name"],
                },
            )
            self._pending[job["id"]] = schedule["id"]
            # A manual run does not move the schedule's own cadence; it only
            # records last-run state. Reconcile still applies auto-prune.
            store.update_backup_schedule(
                schedule["id"],
                last_job_id=job["id"],
                last_run_at=iso_utc(current),
                last_status="queued",
                last_summary="Manual backup queued",
            )
            store.add_audit(
                "backup.schedule",
                "manual",
                f"{schedule['name']} · {job['id']}",
            )
            return job

    def skip_next(self, schedule_id: int) -> dict[str, Any]:
        """Advance next_run_at past the upcoming occurrence."""
        schedule = store.get_backup_schedule(schedule_id)
        if schedule is None:
            raise SchedulerError("Unknown schedule")
        anchor = parse_ts(schedule.get("next_run_at")) or datetime.now(timezone.utc)
        nxt = next_occurrence(schedule, anchor)
        if nxt is None:
            raise SchedulerError("Schedule has no future occurrence")
        store.update_backup_schedule(schedule_id, next_run_at=iso_utc(nxt))
        store.add_audit(
            "backup.schedule",
            "skipped-next",
            f"{schedule['name']} · next run moved to {iso_utc(nxt)}",
        )
        return store.get_backup_schedule(schedule_id) or schedule


manager = BackupScheduler()
