"""Host/container resource metrics for the observability center.

Read-only sources only:
- ``docker stats --no-stream`` for container CPU% / memory usage vs limit.
- ``docker inspect`` RestartCount for container restarts.
- ``shutil.disk_usage`` for host disk free space.

No arbitrary commands are constructed from user input; every docker call is
a fixed argument list against the configured container name.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

from app.config import settings

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _run(args: list[str], timeout: int = 15) -> subprocess.CompletedProcess:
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


def _parse_bytes(text: str) -> float | None:
    text = (text or "").strip()
    if not text or text == "0B":
        return None
    units = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4,
             "KB": 1000, "MB": 1000**2, "GB": 1000**3}
    for suffix, mult in sorted(units.items(), key=lambda kv: -len(kv[0])):
        if text.endswith(suffix):
            try:
                return float(text[: -len(suffix)]) * mult
            except ValueError:
                return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_pct(text: str) -> float | None:
    try:
        return float((text or "").rstrip("%"))
    except ValueError:
        return None


def container_stats() -> dict[str, Any]:
    """Container CPU/memory via a single read-only docker stats sample.

    CPU% from docker stats is an average since container start for a
    one-shot sample on some engines, and a live sample on others; we record
    it with its source label so the UI can present it honestly. Memory
    usage/limit are point-in-time and reliable.
    """
    result: dict[str, Any] = {
        "available": False,
        "cpu_percent": None,
        "cpu_percent_source": "docker stats --no-stream",
        "mem_usage_bytes": None,
        "mem_limit_bytes": None,
        "mem_percent": None,
        "mem_usage": None,
        "mem_limit": None,
        "container_uptime_seconds": None,
        "restart_count": None,
        "error": None,
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        stats = _run(
            ["stats", "--no-stream", "--format", "{{json .}}", settings.container_name],
            timeout=20,
        )
        if stats.returncode != 0 or not stats.stdout.strip():
            result["error"] = (stats.stderr or "docker stats failed").strip()[:300]
            return result
        import json

        sample = json.loads(stats.stdout.strip().splitlines()[0])
        result["cpu_percent"] = _parse_pct(sample.get("CPUPerc"))
        mem_usage = sample.get("MemUsage") or ""
        mem_limit = sample.get("MemPerc") or ""
        # MemUsage looks like "1.2GiB / 3.75GiB"
        if "/" in mem_usage:
            used_s, _, lim_s = mem_usage.partition("/")
            result["mem_usage_bytes"] = _parse_bytes(used_s)
            result["mem_limit_bytes"] = _parse_bytes(lim_s.strip())
        elif mem_usage:
            result["mem_usage_bytes"] = _parse_bytes(mem_usage)
        result["mem_percent"] = _parse_pct(mem_limit)
        if result["mem_usage_bytes"] and result["mem_limit_bytes"]:
            result["mem_percent"] = round(
                100.0 * result["mem_usage_bytes"] / result["mem_limit_bytes"], 1
            )
        result["mem_usage"] = mem_usage.split("/")[0].strip() or None
        result["mem_limit"] = mem_usage.split("/")[1].strip() if "/" in mem_usage else None
    except subprocess.TimeoutExpired:
        result["error"] = "docker stats timed out"
    except Exception as exc:
        result["error"] = str(exc)[:300]

    try:
        insp = _run(
            ["inspect", "--format",
             "{{.State.StartedAt}} {{.RestartCount}}", settings.container_name],
            timeout=15,
        )
        if insp.returncode == 0 and insp.stdout.strip():
            parts = insp.stdout.strip().split()
            if parts:
                started_raw = parts[0]
                try:
                    started = datetime.fromisoformat(started_raw.replace("Z", "+00:00"))
                    result["container_uptime_seconds"] = max(
                        0, int((datetime.now(timezone.utc) - started).total_seconds())
                    )
                except ValueError:
                    pass
            if len(parts) > 1:
                try:
                    result["restart_count"] = int(parts[1])
                except ValueError:
                    pass
    except Exception:
        pass
    return result


def host_disk() -> dict[str, Any]:
    usage = shutil.disk_usage(str(settings.project_root))
    return {
        "free_bytes": usage.free,
        "total_bytes": usage.total,
        "free_gb": round(usage.free / (1024**3), 2),
        "used_percent": round(100.0 * usage.used / usage.total, 1) if usage.total else None,
    }


def monotonic() -> float:
    return time.monotonic()
