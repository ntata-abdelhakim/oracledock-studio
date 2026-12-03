from __future__ import annotations

import time
from typing import Any

from app import docker_state
from app.metrics import metrics


def status() -> dict[str, Any]:
    docker = docker_state.docker_snapshot()
    db = metrics() if docker["container"].get("health") == "healthy" else {
        "connected": False,
        "version": None,
        "schema": _schema(),
        "tables": [],
        "total_rows": 0,
        "schema_size_bytes": 0,
        "active_sessions": None,
        "quota": [],
        "latency_ms": 0,
        "error": "container is not healthy",
    }
    return {
        "generated_at": docker["generated_at"],
        "app": {
            "name": _settings().app_name,
            "version": _settings().version,
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "container": docker["container"],
        "database": db,
        "volume": docker["volume"],
        "legacy": docker["legacy"],
        "disk": docker["disk"],
        "endpoint": docker["endpoint"],
        "errors": docker["errors"] + ([db["error"]] if db.get("error") else []),
    }


def _schema() -> str:
    return _settings().schema


def _settings():
    from app.config import settings

    return settings
