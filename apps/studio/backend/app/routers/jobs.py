from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import backups, jobs, store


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


@router.get("/backups/{name}/download")
def download_backup(name: str) -> FileResponse:
    try:
        path = backups.dump_path(name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Dump not found")
    return FileResponse(path, filename=name, media_type="application/octet-stream")
