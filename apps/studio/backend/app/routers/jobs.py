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
    enabled: bool = False
    interval_hours: int = Field(24, ge=1, le=168)
    retention_keep: int = Field(5, ge=1, le=50)
    auto_prune: bool = False


class RetentionRequest(BaseModel):
    keep: int = Field(5, ge=1, le=50)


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


@router.get("/backups/schedule")
def get_backup_schedule() -> dict:
    return {
        "schedule": store.get_backup_schedule(),
        "scheduler": scheduler.manager.status(),
    }


@router.put("/backups/schedule")
def update_backup_schedule(payload: ScheduleRequest) -> dict:
    current = store.get_backup_schedule()
    now = datetime.now(timezone.utc)
    next_run = current["next_run_at"]
    due = scheduler.parse_ts(next_run)
    if payload.enabled:
        if (
            not current["enabled"]
            or payload.interval_hours != current["interval_hours"]
            or due is None
            or due <= now
        ):
            next_run = scheduler.compute_next_run(payload.interval_hours, now)
    else:
        next_run = None

    updated = store.update_backup_schedule(
        enabled=payload.enabled,
        interval_hours=payload.interval_hours,
        retention_keep=payload.retention_keep,
        auto_prune=payload.auto_prune,
        next_run_at=next_run,
    )
    store.add_audit(
        "backup.schedule",
        "updated",
        f"enabled={payload.enabled} · every {payload.interval_hours}h · "
        f"keep {payload.retention_keep} · auto-prune={payload.auto_prune} · "
        f"next={next_run or 'paused'}",
    )
    return {"schedule": updated, "scheduler": scheduler.manager.status()}


@router.post("/backups/schedule/run")
def run_scheduled_backup() -> dict:
    try:
        job = scheduler.manager.run_now()
    except scheduler.SchedulerError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except jobs.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "job": job,
        "schedule": store.get_backup_schedule(),
        "scheduler": scheduler.manager.status(),
    }


@router.post("/backups/retention/preview")
def preview_retention(payload: RetentionRequest) -> dict:
    try:
        preview = backups.retention_preview(payload.keep)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    store.add_audit(
        "backup.retention.preview",
        "succeeded",
        f"keep {payload.keep} · {len(preview['delete'])} candidate(s) · "
        f"{preview['delete_bytes']} bytes",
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
        applied = backups.retention_apply(payload.keep)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    status = "succeeded" if not applied["errors"] else "partial"
    store.add_audit(
        "backup.retention.apply",
        status,
        f"keep {payload.keep} · deleted {applied['deleted_count']} · "
        f"freed {applied['freed_bytes']} bytes",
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
