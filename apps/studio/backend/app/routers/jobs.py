from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import backups, jobs, scheduler, store


router = APIRouter()
OPS_ACTIONS = {"start", "stop", "restart", "recreate"}
TEST_MODES = {"safe": "tests_safe", "full": "tests_full"}


class ActionRequest(BaseModel):
    confirm: str | None = None
    dump: str | None = None


class TestRequest(BaseModel):
    mode: Literal["safe", "full"] = "safe"
    confirm: str | None = None


class BackupRestoreRequest(BaseModel):
    dump: str | None = None
    confirm: str | None = None


class ScheduleRequest(BaseModel):
    name: str | None = None
    kind: Literal["interval", "daily", "weekly"] | None = None
    interval_hours: int | None = Field(None, ge=1, le=168)
    run_at: str | None = None
    days_of_week: list[int] | None = None
    enabled: bool | None = None
    retention_keep: int | None = Field(None, ge=1, le=50)
    history_keep: int | None = Field(None, ge=1, le=500)
    auto_prune: bool | None = None
    catch_up: Literal["run", "skip"] | None = None
    next_run_at: str | None = None


class RetentionRequest(BaseModel):
    keep: int = Field(5, ge=1, le=50)
    history_keep: int | None = Field(None, ge=1, le=500)


class RetentionApplyRequest(RetentionRequest):
    confirm: str | None = None


@router.post("/ops/{action}")
def run_action(action: str, payload: ActionRequest | None = None) -> dict:
    if action not in OPS_ACTIONS:
        raise HTTPException(status_code=404, detail=f"Unknown action {action!r}")
    body = payload or ActionRequest()
    params = {"confirm": body.confirm} if body.confirm else {}
    try:
        job = jobs.manager.submit(action, params)
    except jobs.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"job": job}


@router.get("/jobs")
def list_jobs(
    limit: int = Query(20, ge=1, le=100),
    kind: str | None = Query(None),
) -> dict:
    items = store.list_jobs(limit, kind)
    for item in items:
        item["output"] = (item.get("output") or "")[-400:]
    return {"jobs": items}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, tail: int = Query(0, ge=0, le=4000)) -> dict:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    live = jobs.manager.live_output(job_id)
    output = "\n".join(live) if live is not None else (job.get("output") or "")
    if tail:
        output = "\n".join(output.splitlines()[-tail:])
    job["output"] = output
    return {"job": job}


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict:
    try:
        return {"job": jobs.manager.cancel(job_id)}
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found")


@router.post("/tests/run")
def run_tests(payload: TestRequest) -> dict:
    kind = TEST_MODES[payload.mode]
    params = {"confirm": payload.confirm} if payload.confirm else {}
    try:
        job = jobs.manager.submit(kind, params)
    except jobs.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"job": job}


@router.get("/backups")
def get_backups() -> dict:
    return {"dumps": backups.list_dumps(), "restore_logs": backups.restore_logs()}


@router.post("/backups/run")
def run_backup() -> dict:
    try:
        job = jobs.manager.submit("backup", {})
    except jobs.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"job": job}


@router.post("/backups/restore")
def run_restore(payload: BackupRestoreRequest) -> dict:
    if payload.dump:
        names = {item["name"] for item in backups.list_dumps()}
        if payload.dump not in names:
            raise HTTPException(status_code=400, detail="Unknown dump file")
    params = {"confirm": payload.confirm or "", "dump": payload.dump}
    try:
        job = jobs.manager.submit("restore", params)
    except jobs.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"job": job}


@router.get("/backups/logs")
def get_backup_logs(
    name: str | None = Query(None),
    tail: int = Query(200, ge=20, le=2000),
) -> dict:
    if name:
        try:
            return backups.log_tail(name, tail)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Log not found")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    return {"logs": backups.restore_logs()}


def _schedule_payload(payload: ScheduleRequest) -> dict:
    return {
        key: value
        for key, value in payload.model_dump(exclude_unset=True).items()
        if value is not None or key in {"run_at", "next_run_at", "history_keep"}
    }


def _validate_effective(schedule: dict) -> None:
    "Validate the merged schedule state, not just the fields being changed."
    kind = schedule.get("kind") or "interval"
    if kind in {"daily", "weekly"} and not schedule.get("run_at"):
        raise scheduler.SchedulerError("run_at is required for daily and weekly schedules")
    if kind == "weekly" and not schedule.get("days_of_week"):
        raise scheduler.SchedulerError("days_of_week is required for weekly schedules")


def _resolve_next_run(schedule: dict, enabled: bool, explicit: str | None) -> str | None:
    if explicit is not None:
        parsed = scheduler.parse_ts(explicit)
        return scheduler.iso_utc(parsed) if parsed else None
    if not enabled:
        return None
    current = datetime.now(timezone.utc)
    nxt = scheduler.next_occurrence(schedule, current)
    return scheduler.iso_utc(nxt) if nxt else None


@router.get("/backups/schedules")
def list_backup_schedules() -> dict:
    return {
        "schedules": store.list_backup_schedules(),
        "scheduler": scheduler.manager.status(),
        "disk": backups.disk_guard(),
    }


@router.post("/backups/schedules")
def create_backup_schedule(payload: ScheduleRequest) -> dict:
    fields = _schedule_payload(payload)
    fields.setdefault("enabled", False)
    try:
        cleaned = scheduler.validate_schedule_fields(fields)
        schedule = store.create_backup_schedule(cleaned)
    except scheduler.SchedulerError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise HTTPException(status_code=409, detail="Schedule name already exists")
        raise
    try:
        _validate_effective(schedule)
    except scheduler.SchedulerError as exc:
        store.delete_backup_schedule(schedule["id"])
        raise HTTPException(status_code=400, detail=str(exc))
    if schedule["enabled"]:
        nxt = _resolve_next_run(schedule, True, fields.get("next_run_at"))
        schedule = store.update_backup_schedule(schedule["id"], next_run_at=nxt) or schedule
    store.add_audit(
        "backup.schedule",
        "created",
        f"{schedule['name']} · {schedule['kind']} · enabled={schedule['enabled']}",
    )
    return {"schedule": schedule, "scheduler": scheduler.manager.status()}


@router.put("/backups/schedules/{schedule_id}")
def update_backup_schedule(schedule_id: int, payload: ScheduleRequest) -> dict:
    current = store.get_backup_schedule(schedule_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Unknown schedule")
    fields = _schedule_payload(payload)
    try:
        cleaned = scheduler.validate_schedule_fields(fields)
    except scheduler.SchedulerError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    merged = {**current, **cleaned}
    enabled = merged["enabled"]
    rule_changed = bool(
        {"kind", "interval_hours", "run_at", "days_of_week"} & set(cleaned)
    )
    try:
        _validate_effective(merged)
    except scheduler.SchedulerError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if "next_run_at" in cleaned:
        nxt = cleaned["next_run_at"]
    elif not enabled:
        nxt = None
    elif rule_changed or not current["next_run_at"] or (
        scheduler.parse_ts(current["next_run_at"]) or datetime.max.replace(tzinfo=timezone.utc)
    ) <= datetime.now(timezone.utc):
        nxt = _resolve_next_run(merged, True, None)
    else:
        nxt = current["next_run_at"]

    cleaned["next_run_at"] = nxt
    try:
        updated = store.update_backup_schedule(schedule_id, **cleaned)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise HTTPException(status_code=409, detail="Schedule name already exists")
        raise
    if updated is None:
        raise HTTPException(status_code=404, detail="Unknown schedule")
    store.add_audit(
        "backup.schedule",
        "updated",
        f"{updated['name']} · enabled={updated['enabled']} · "
        f"{updated['kind']} · next={updated['next_run_at'] or 'paused'}",
    )
    return {"schedule": updated, "scheduler": scheduler.manager.status()}


@router.delete("/backups/schedules/{schedule_id}")
def delete_backup_schedule(schedule_id: int) -> dict:
    current = store.get_backup_schedule(schedule_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Unknown schedule")
    store.delete_backup_schedule(schedule_id)
    store.add_audit(
        "backup.schedule",
        "deleted",
        f"{current['name']} · {current['kind']}",
    )
    return {"deleted": schedule_id, "scheduler": scheduler.manager.status()}


@router.post("/backups/schedules/{schedule_id}/run")
def run_scheduled_backup(schedule_id: int) -> dict:
    try:
        job = scheduler.manager.run_now(schedule_id)
    except scheduler.SchedulerError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except jobs.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "job": job,
        "schedule": store.get_backup_schedule(schedule_id),
        "scheduler": scheduler.manager.status(),
    }


@router.post("/backups/schedules/{schedule_id}/skip")
def skip_scheduled_backup(schedule_id: int) -> dict:
    try:
        schedule = scheduler.manager.skip_next(schedule_id)
    except scheduler.SchedulerError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"schedule": schedule, "scheduler": scheduler.manager.status()}


@router.post("/backups/retention/preview")
def preview_retention(payload: RetentionRequest) -> dict:
    try:
        preview = backups.retention_preview(
            payload.keep, payload.history_keep
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    history_note = ""
    if preview.get("history"):
        history = preview["history"]
        history_note = (
            f" · history keep {history['jobs']['keep']}: "
            f"{history['jobs']['delete_count']} job(s), "
            f"{len(history['restore_logs']['delete'])} log(s)"
        )
    store.add_audit(
        "backup.retention.preview",
        "succeeded",
        f"keep {payload.keep} · {len(preview['delete'])} candidate(s) · "
        f"{preview['delete_bytes']} bytes{history_note}",
    )
    return {"retention": preview}


@router.post("/backups/retention/apply")
def apply_retention(payload: RetentionApplyRequest) -> dict:
    if payload.confirm != "PRUNE":
        raise HTTPException(
            status_code=400, detail="Confirmation token PRUNE is required"
        )
    for job in store.list_jobs(limit=20):
        if job["kind"] in {"backup", "restore"} and job["status"] in {
            "queued",
            "running",
        }:
            raise HTTPException(
                status_code=409,
                detail="A backup or restore is queued or running; retention is blocked",
            )
    try:
        applied = backups.retention_apply(payload.keep, payload.history_keep)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    status = "succeeded" if not applied["errors"] else "partial"
    history_note = ""
    if applied.get("history"):
        history = applied["history"]
        history_note = (
            f" · history: {history['restore_logs_deleted_count']} log(s), "
            f"{history['jobs_deleted']} job(s)"
        )
    store.add_audit(
        "backup.retention.apply",
        status,
        f"keep {payload.keep} · deleted {applied['deleted_count']} · "
        f"freed {applied['freed_bytes']} bytes{history_note}",
    )
    return {"retention": applied}


@router.get("/backups/{name}/download")
def download_backup(name: str) -> FileResponse:
    try:
        path = backups.dump_path(name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Dump not found")
    return FileResponse(path, filename=name, media_type="application/octet-stream")
