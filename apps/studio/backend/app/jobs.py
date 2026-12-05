from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from app import backups, notify, store
from app.config import settings
from app.docker_state import CREATE_NO_WINDOW


CONFIRMATIONS = {
    "stop": "STOP",
    "restart": "RESTART",
    "recreate": "RECREATE",
    "restore": "RESTORE",
    "tests_full": "FULL",
}

KINDS = {
    "start",
    "stop",
    "restart",
    "recreate",
    "backup",
    "restore",
    "tests_safe",
    "tests_full",
}

MAX_OUTPUT_LINES = 4000

# Wall-clock caps keep a wedged wrapper from blocking the single worker
# forever. They are deliberately generous: Oracle start/restart and a full
# Data Pump restore are slow on an 8 GB laptop.
DEFAULT_JOB_TIMEOUT = 1800
JOB_TIMEOUTS = {
    "start": 900,
    "stop": 600,
    "restart": 1200,
    "recreate": 1200,
    "backup": 1800,
    "restore": 3600,
    "tests_safe": 1800,
    "tests_full": 7200,
}

_BACKUP_OK_RE = re.compile(
    r"BACKUP_OK dump=(?P<dump>\S+) bytes=(?P<bytes>\d+) log=(?P<log>.+?)\s*$"
)
_BACKUP_CHECKSUM_RE = re.compile(r"backup: checksum\s+(?P<checksum>[0-9a-fA-F]{64})\b")
_RESTORE_OK_RE = re.compile(r"RESTORE_OK target=(?P<target>\S+).*")
_RESTORE_PROOF_RE = re.compile(r"RESTORE_PROOF\s+(?P<json>\{.*\})\s*$")


class JobError(ValueError):
    pass


def _last_match(pattern: re.Pattern[str], lines: list[str]) -> re.Match[str] | None:
    for line in reversed(lines):
        match = pattern.search(line)
        if match:
            return match
    return None


def _restore_manifest(lines: list[str]) -> dict[str, Any] | None:
    match = _last_match(_RESTORE_PROOF_RE, lines)
    if not match:
        return None
    try:
        payload = json.loads(match.group("json"))
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    if not isinstance(payload.get("tables"), list):
        payload["tables"] = []
    return payload


def build_result(
    kind: str,
    lines: list[str],
    status: str,
    exit_code: int | None,
    timed_out: bool,
    duration_ms: int,
    timeout_seconds: int,
) -> dict[str, Any]:
    """Shape a compact, UI-friendly result without hiding the streamed log."""
    ok = status == "succeeded"
    result: dict[str, Any] = {
        "type": kind,
        "ok": ok,
        "status": status,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "duration_ms": duration_ms,
        "summary": "Completed" if ok else "Job failed",
    }
    if timed_out:
        result["summary"] = f"Timed out after {timeout_seconds}s"
    elif status == "cancelled":
        result["summary"] = "Cancelled"
    elif status == "interrupted":
        result["summary"] = "Interrupted by a server restart"

    if kind == "backup":
        match = _last_match(_BACKUP_OK_RE, lines)
        checksum_match = _last_match(_BACKUP_CHECKSUM_RE, lines)
        dump: dict[str, Any] = {
            "name": None,
            "bytes": None,
            "checksum": checksum_match.group("checksum").lower()
            if checksum_match
            else None,
            "log": None,
        }
        if match:
            dump["name"] = Path(match.group("dump")).name
            dump["bytes"] = int(match.group("bytes"))
            dump["log"] = Path(match.group("log")).name
        result["dump"] = dump
        if ok and match:
            verified = " · checksum recorded" if dump["checksum"] else ""
            result["summary"] = (
                f"Backup complete: {dump['name']} · {dump['bytes']} bytes{verified}"
            )
        elif ok:
            result["summary"] = "Backup finished without a BACKUP_OK marker"

    elif kind == "restore":
        manifest = _restore_manifest(lines)
        result["manifest"] = manifest
        if manifest:
            result["target"] = manifest.get("target")
            verified = manifest.get("verified_tables")
            total = manifest.get("target_tables")
            rows = manifest.get("target_rows")
            if manifest.get("error"):
                result["summary"] = str(manifest["error"])[:300]
            elif isinstance(verified, int) and isinstance(total, int):
                row_text = f" · {rows} rows" if isinstance(rows, int) else ""
                result["summary"] = f"Restore verified: {verified}/{total} tables{row_text}"
            elif ok:
                result["summary"] = "Restore completed with a manifest"
        else:
            match = _last_match(_RESTORE_OK_RE, lines)
            if match:
                result["target"] = match.group("target")
            if ok:
                result["summary"] = (
                    "Restore completed without a per-table manifest"
                    if not match
                    else f"Restore completed into {match.group('target')}"
                )
    return result


def _ps(script: str, *args: str) -> list[str]:
    return [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(settings.scripts_dir / script),
        *args,
    ]


def build_commands(kind: str, params: dict[str, Any]) -> list[list[str]]:
    if kind == "start":
        return [_ps("start.ps1")]
    if kind == "stop":
        return [_ps("stop.ps1")]
    if kind == "restart":
        return [_ps("stop.ps1"), _ps("start.ps1")]
    if kind == "recreate":
        return [_ps("recreate.ps1")]
    if kind == "backup":
        return [_ps("backup.ps1")]
    if kind == "restore":
        dump = params.get("dump")
        args = ["-DumpFile", str(dump)] if dump else []
        return [_ps("restore.ps1", *args)]
    if kind == "tests_safe":
        return [_ps("test.ps1")]
    if kind == "tests_full":
        return [_ps("test.ps1", "-IncludePersistence", "-IncludeBackupRestore")]
    raise JobError(f"Unknown job kind {kind!r}")


class JobManager:
    def __init__(self) -> None:
        self._queue: queue.Queue[str] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._processes: dict[str, subprocess.Popen[str]] = {}
        self._cancel: set[str] = set()
        self._timeouts: set[str] = set()
        self._live: dict[str, list[str]] = {}
        self._current: str | None = None

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._worker, name="studio-jobs", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            for process in list(self._processes.values()):
                self._terminate(process)
        if self._thread:
            self._thread.join(timeout=3)

    def submit(self, kind: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if kind not in KINDS:
            raise JobError(f"Unknown job kind {kind!r}")
        params = params or {}
        expected = CONFIRMATIONS.get(kind)
        if expected and str(params.get("confirm", "")) != expected:
            raise JobError(f"Confirmation token {expected} is required for {kind}")
        if kind == "backup":
            try:
                backups.ensure_backup_disk_space()
            except ValueError as exc:
                raise JobError(str(exc))
        job = store.create_job(kind, params)
        store.add_audit(f"job.{kind}", "queued", job["id"])
        self._queue.put(job["id"])
        return job

    def cancel(self, job_id: str) -> dict[str, Any]:
        job = store.get_job(job_id)
        if not job:
            raise KeyError(job_id)
        with self._lock:
            self._cancel.add(job_id)
            process = self._processes.get(job_id)
        if job["status"] == "queued":
            store.update_job(
                job_id,
                status="cancelled",
                finished_at=store.now(),
                result={
                    "type": job["kind"],
                    "ok": False,
                    "status": "cancelled",
                    "timed_out": False,
                    "summary": "Cancelled before start",
                },
            )
            store.add_audit(f"job.{job['kind']}", "cancelled", job_id)
        elif job["status"] == "running" and process is not None:
            self._terminate(process)
        return store.get_job(job_id) or job

    def live_output(self, job_id: str) -> list[str] | None:
        with self._lock:
            lines = self._live.get(job_id)
            return list(lines) if lines is not None else None

    def _terminate(self, process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                    creationflags=CREATE_NO_WINDOW,
                )
            else:
                process.terminate()
        except Exception:
            try:
                process.kill()
            except Exception:
                pass

    def _watchdog(
        self, job_id: str, deadline: float, timeout_seconds: int
    ) -> None:
        """Terminate a job's current process when its wall-clock cap expires."""
        while not self._stop.is_set():
            with self._lock:
                if self._current != job_id or job_id in self._cancel:
                    return
                process = self._processes.get(job_id)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if process is None or process.poll() is not None:
                    return
                with self._lock:
                    self._timeouts.add(job_id)
                self._terminate(process)
                return
            time.sleep(min(remaining, 1.0))

    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                job_id = self._queue.get(timeout=1)
            except queue.Empty:
                continue
            job = store.get_job(job_id)
            if not job:
                continue
            if job["status"] == "cancelled":
                continue
            with self._lock:
                self._current = job_id
            try:
                self._run(job)
            finally:
                with self._lock:
                    self._current = None
                    self._live.pop(job_id, None)
                    self._processes.pop(job_id, None)
                    self._cancel.discard(job_id)
                    self._timeouts.discard(job_id)

    def _run(self, job: dict[str, Any]) -> None:
        job_id = job["id"]
        kind = job["kind"]
        params = job.get("params") or {}
        lines: list[str] = []
        with self._lock:
            self._live[job_id] = lines
        store.update_job(job_id, status="running", started_at=store.now())
        store.add_audit(f"job.{kind}", "running", job_id)

        status = "succeeded"
        exit_code: int | None = 0
        error: str | None = None
        timeout_seconds = JOB_TIMEOUTS.get(kind, DEFAULT_JOB_TIMEOUT)
        started_monotonic = time.monotonic()
        deadline = started_monotonic + timeout_seconds
        threading.Thread(
            target=self._watchdog,
            args=(job_id, deadline, timeout_seconds),
            name=f"studio-job-timeout-{job_id}",
            daemon=True,
        ).start()

        try:
            commands = build_commands(kind, params)
            for command in commands:
                if job_id in self._cancel:
                    status = "cancelled"
                    break
                if time.monotonic() >= deadline:
                    status = "failed"
                    error = f"Job exceeded the {timeout_seconds}s timeout"
                    self._timeouts.add(job_id)
                    break
                process = subprocess.Popen(
                    command,
                    cwd=str(settings.project_root),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=CREATE_NO_WINDOW,
                )
                with self._lock:
                    self._processes[job_id] = process
                if process.stdout:
                    for raw_line in process.stdout:
                        line = raw_line.rstrip("\r\n")
                        lines.append(line)
                        if len(lines) > MAX_OUTPUT_LINES:
                            del lines[: len(lines) - MAX_OUTPUT_LINES]
                        if len(lines) % 40 == 0:
                            store.update_job(job_id, output="\n".join(lines))
                        if job_id in self._cancel:
                            self._terminate(process)
                            break
                exit_code = process.wait()
                with self._lock:
                    self._processes.pop(job_id, None)
                if job_id in self._cancel:
                    status = "cancelled"
                    break
                if job_id in self._timeouts:
                    status = "failed"
                    error = f"Job exceeded the {timeout_seconds}s timeout"
                    break
                if exit_code != 0:
                    status = "failed"
                    error = f"{command[-1]} exited with code {exit_code}"
                    break
        except Exception as exc:
            status = "failed"
            error = str(exc)[:1000]
        finally:
            if status == "cancelled":
                exit_code = exit_code or None
            duration_ms = int((time.monotonic() - started_monotonic) * 1000)
            result = build_result(
                kind,
                lines,
                status,
                exit_code,
                job_id in self._timeouts,
                duration_ms,
                timeout_seconds,
            )
            store.update_job(
                job_id,
                status=status,
                exit_code=exit_code,
                finished_at=store.now(),
                error=error,
                output="\n".join(lines),
                result=result,
            )
            store.add_audit(f"job.{kind}", status, job_id + (f" ({error})" if error else ""))
            if kind == "backup" and status == "succeeded":
                dump_name = (result.get("dump") or {}).get("name")
                if dump_name:
                    replication = backups.replicate_dump(dump_name)
                    if replication is not None:
                        store.add_audit(
                            "backup.replicate",
                            "ok" if replication.get("ok") else "error",
                            f"{dump_name} -> {replication.get('target') or replication.get('error')}",
                        )
            notify.notify_job(job_id, kind, status, result)


manager = JobManager()
