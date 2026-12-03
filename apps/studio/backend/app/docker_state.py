from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from app.config import settings


CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
LEGACY_CONTAINERS = ("oracle-db", "funny_mccarthy")
_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_LOCK = threading.Lock()
_TTL = 20.0


def _run(args: list[str], timeout: int = 90) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", *args],
        cwd=str(settings.project_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        creationflags=CREATE_NO_WINDOW,
    )


def engine_probe(timeout: int = 6) -> dict[str, Any]:
    """Read-only probe of the Docker engine.

    Used by the health center so an unavailable engine is reported as
    ``unknown`` rather than being mistaken for a healthy or failed platform.
    """
    started = time.perf_counter()
    try:
        result = _run(["version", "--format", "{{.Server.Version}}"], timeout=timeout)
    except subprocess.TimeoutExpired:
        return {
            "available": False,
            "server_version": None,
            "error": f"docker version timed out after {timeout}s",
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    except Exception as exc:
        return {
            "available": False,
            "server_version": None,
            "error": str(exc)[:300],
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    output = (result.stdout or "").strip().splitlines()
    stderr = (result.stderr or "").strip()
    if result.returncode != 0 or not output:
        return {
            "available": False,
            "server_version": None,
            "error": (stderr or "docker engine unavailable")[:300],
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    return {
        "available": True,
        "server_version": output[0].strip(),
        "error": None,
        "latency_ms": int((time.perf_counter() - started) * 1000),
    }


def _seconds_since(value: str | None) -> int | None:
    if not value or value.startswith("0001-"):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return max(int((datetime.now(timezone.utc) - parsed).total_seconds()), 0)
    except ValueError:
        return None


def _project_container() -> dict[str, Any]:
    result = _run(["inspect", settings.container_name])
    if result.returncode != 0 or not result.stdout.strip():
        return {
            "name": settings.container_name,
            "id": None,
            "exists": False,
            "status": "missing",
            "health": "missing",
            "started_at": None,
            "uptime_seconds": None,
            "image": None,
            "error": (result.stderr or "").strip()[:500] or None,
        }
    try:
        import json

        item = json.loads(result.stdout)[0]
    except Exception as exc:
        return {
            "name": settings.container_name,
            "id": None,
            "exists": False,
            "status": "unknown",
            "health": "unknown",
            "started_at": None,
            "uptime_seconds": None,
            "image": None,
            "error": str(exc)[:500],
        }
    state = item.get("State") or {}
    health = (state.get("Health") or {}).get("Status") or state.get("Status") or "unknown"
    return {
        "name": (item.get("Name") or "/" + settings.container_name).lstrip("/"),
        "id": (item.get("Id") or "")[:12] or None,
        "exists": True,
        "status": state.get("Status") or "unknown",
        "health": health,
        "started_at": state.get("StartedAt"),
        "uptime_seconds": _seconds_since(state.get("StartedAt")),
        "image": (item.get("Config") or {}).get("Image"),
        "error": None,
    }


def _legacy_containers() -> list[dict[str, Any]]:
    result = _run(["inspect", *LEGACY_CONTAINERS])
    found: dict[str, dict[str, Any]] = {}
    if result.stdout.strip():
        try:
            import json

            for item in json.loads(result.stdout):
                name = (item.get("Name") or "").lstrip("/")
                state = item.get("State") or {}
                found[name] = {
                    "name": name,
                    "status": state.get("Status") or "unknown",
                    "exit_code": state.get("ExitCode"),
                    "oom": bool(state.get("OOMKilled")),
                }
        except Exception:
            pass
    return [
        found.get(
            name,
            {"name": name, "status": "missing", "exit_code": None, "oom": False},
        )
        for name in LEGACY_CONTAINERS
    ]


def _volume() -> dict[str, Any]:
    result = _run(
        ["volume", "inspect", settings.volume_name, "--format", "{{.Mountpoint}}"]
    )
    if result.returncode != 0 or not result.stdout.strip():
        return {"name": settings.volume_name, "exists": False, "mountpoint": None}
    return {
        "name": settings.volume_name,
        "exists": True,
        "mountpoint": result.stdout.strip().splitlines()[0],
    }


def _disk() -> dict[str, Any]:
    usage = shutil.disk_usage(str(settings.project_root))
    return {
        "free_bytes": usage.free,
        "total_bytes": usage.total,
        "free_gb": round(usage.free / (1024 ** 3), 2),
    }


def docker_snapshot(force: bool = False) -> dict[str, Any]:
    now = time.monotonic()
    with _LOCK:
        if not force and _CACHE["data"] and now - _CACHE["ts"] < _TTL:
            return _CACHE["data"]
        started = time.perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=3) as pool:
                container_future = pool.submit(_project_container)
                volume_future = pool.submit(_volume)
                legacy_future = pool.submit(_legacy_containers)
                container = container_future.result()
                volume = volume_future.result()
                legacy = legacy_future.result()
            errors = [container["error"]] if container.get("error") else []
            data = {
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "container": container,
                "volume": volume,
                "legacy": legacy,
                "disk": _disk(),
                "endpoint": {
                    "host": os.environ.get("ORACLE_BIND_HOST", "127.0.0.1"),
                    "port": settings.oracle_port,
                    "service": settings.oracle_service,
                },
                "errors": errors,
            }
        except Exception as exc:
            data = {
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "container": {
                    "name": settings.container_name,
                    "id": None,
                    "exists": False,
                    "status": "unknown",
                    "health": "unknown",
                    "started_at": None,
                    "uptime_seconds": None,
                    "image": None,
                    "error": str(exc)[:500],
                },
                "volume": {"name": settings.volume_name, "exists": False, "mountpoint": None},
                "legacy": [],
                "disk": _disk(),
                "endpoint": {
                    "host": os.environ.get("ORACLE_BIND_HOST", "127.0.0.1"),
                    "port": settings.oracle_port,
                    "service": settings.oracle_service,
                },
                "errors": [str(exc)[:500]],
            }
        _CACHE["ts"] = now
        _CACHE["data"] = data
        return data


def container_logs(tail: int = 200) -> dict[str, Any]:
    tail = max(20, min(int(tail), 2000))
    result = _run(["logs", "--timestamps", "--tail", str(tail), settings.container_name], timeout=60)
    output = (result.stdout or "").splitlines()
    error = (result.stderr or "").strip()
    if result.returncode != 0 and not output:
        raise RuntimeError(error or "docker logs failed")
    return {"source": "container", "lines": output, "error": error or None}
