from __future__ import annotations

import hashlib
import json
import platform
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import oracledb

from app import db, docker_state
from app.config import settings
from app.health import timed_probe


CREATE_NO_WINDOW = docker_state.CREATE_NO_WINDOW
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_LOCK = threading.Lock()
_TTL = 60.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_error(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return text[0][:300] if text else exc.__class__.__name__


def _run(args: list[str], timeout: int = 8) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        cwd=str(settings.project_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        creationflags=CREATE_NO_WINDOW,
    )


def _git_state() -> dict[str, Any]:
    try:
        branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], timeout=5)
        commit = _run(["git", "rev-parse", "HEAD"], timeout=5)
        status = _run(["git", "status", "--porcelain"], timeout=5)
    except Exception as exc:  # noqa: BLE001 - fingerprint must degrade
        return {
            "available": False,
            "branch": None,
            "commit": None,
            "commit_short": None,
            "dirty": None,
            "changed_files": None,
            "error": _clean_error(exc),
        }
    if branch.returncode != 0 or commit.returncode != 0:
        error = (branch.stderr or commit.stderr or "git repository unavailable").strip()
        return {
            "available": False,
            "branch": None,
            "commit": None,
            "commit_short": None,
            "dirty": None,
            "changed_files": None,
            "error": error[:300],
        }
    changed = [line for line in (status.stdout or "").splitlines() if line.strip()]
    sha = (commit.stdout or "").strip().splitlines()[0]
    return {
        "available": True,
        "branch": (branch.stdout or "").strip().splitlines()[0],
        "commit": sha,
        "commit_short": sha[:12],
        "dirty": bool(changed),
        "changed_files": len(changed),
        "error": None,
    }


def _compose_image() -> dict[str, Any]:
    compose = settings.project_root / "compose.yaml"
    if not compose.exists():
        return {"reference": None, "digest": None, "pinned": False, "error": "compose.yaml missing"}
    try:
        text = compose.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"reference": None, "digest": None, "pinned": False, "error": _clean_error(exc)}
    match = re.search(r"^\s*image:\s*(\S+)\s*$", text, re.MULTILINE)
    if not match:
        return {"reference": None, "digest": None, "pinned": False, "error": "image not found"}
    reference = match.group(1)
    digest_match = re.search(r"@sha256:([0-9a-f]{64})", reference)
    return {
        "reference": reference,
        "digest": digest_match.group(1) if digest_match else None,
        "pinned": bool(digest_match),
        "error": None,
    }


def _docker_versions() -> dict[str, Any]:
    engine, error, latency_ms = timed_probe(docker_state.engine_probe, 8, 6)
    engine = engine or {
        "available": False,
        "server_version": None,
        "error": error,
        "latency_ms": latency_ms,
    }
    compose_version = None
    compose_error = None
    try:
        result = _run(["docker", "compose", "version", "--short"], timeout=6)
        if result.returncode == 0 and (result.stdout or "").strip():
            compose_version = (result.stdout or "").strip().splitlines()[0]
        else:
            compose_error = (result.stderr or "docker compose unavailable").strip()[:300]
    except Exception as exc:  # noqa: BLE001
        compose_error = _clean_error(exc)
    return {
        "engine_available": bool(engine.get("available")),
        "server_version": engine.get("server_version"),
        "engine_error": engine.get("error") or error,
        "engine_latency_ms": engine.get("latency_ms", latency_ms),
        "compose_version": compose_version,
        "compose_error": compose_error,
    }


def _container_info(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if not snapshot:
        return {"name": settings.container_name, "id": None, "image": None, "status": None}
    container = snapshot.get("container") or {}
    return {
        "name": container.get("name") or settings.container_name,
        "id": container.get("id"),
        "image": container.get("image"),
        "status": container.get("status"),
        "health": container.get("health"),
    }


def _volume_info(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if not snapshot:
        return {"name": settings.volume_name, "exists": False, "mountpoint": None}
    volume = snapshot.get("volume") or {}
    return {
        "name": volume.get("name") or settings.volume_name,
        "exists": bool(volume.get("exists")),
        "mountpoint": volume.get("mountpoint"),
    }


def _oracle_version(cur: oracledb.Cursor) -> str | None:
    queries = (
        "SELECT version_full FROM v$instance",
        "SELECT version FROM product_component_version "
        "WHERE product LIKE 'Oracle Database%' FETCH FIRST 1 ROWS ONLY",
        "SELECT banner FROM v$version",
    )
    for sql in queries:
        try:
            cur.execute(sql)
            row = cur.fetchone()
            if row and row[0]:
                value = str(row[0])
                match = re.search(r"Release\s+([0-9][0-9.]*)", value)
                return match.group(1) if match else value
        except oracledb.Error:
            continue
    return None


def _oracle_identity() -> dict[str, Any]:
    try:
        with db.connection() as conn:
            with conn.cursor() as cur:
                cur.call_timeout = 5000
                cur.execute(
                    "SELECT SYS_CONTEXT('USERENV','CON_NAME'), "
                    "SYS_CONTEXT('USERENV','DB_NAME') FROM dual"
                )
                row = cur.fetchone()
                cur.execute(
                    "SELECT COUNT(*) FROM all_tables WHERE owner = :owner",
                    owner=settings.schema,
                )
                tables = int(cur.fetchone()[0] or 0)
                return {
                    "connected": True,
                    "version": _oracle_version(cur),
                    "pdb": str(row[0]) if row and row[0] else None,
                    "db_name": str(row[1]) if row and row[1] else None,
                    "schema": settings.schema,
                    "tables": tables,
                    "error": None,
                }
    except Exception as exc:  # noqa: BLE001 - fingerprint must degrade
        return {
            "connected": False,
            "version": None,
            "pdb": None,
            "db_name": None,
            "schema": settings.schema,
            "tables": None,
            "error": _clean_error(exc),
        }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _init_hashes() -> dict[str, Any]:
    root = settings.project_root
    candidates: list[Path] = []
    sql_dir = root / "database" / "init" / "sql"
    if sql_dir.is_dir():
        candidates.extend(sorted(sql_dir.glob("*.sql")))
    bootstrap = root / "database" / "init" / "00_bootstrap.sh"
    if bootstrap.exists():
        candidates.append(bootstrap)
    modules = []
    combined = hashlib.sha256()
    for path in candidates:
        try:
            sha = _sha256_file(path)
            size = path.stat().st_size
        except OSError:
            continue
        relative = path.relative_to(root).as_posix()
        modules.append({"path": relative, "bytes": size, "sha256": sha})
        combined.update(f"{relative}:{sha}\n".encode("utf-8"))
    return {
        "count": len(modules),
        "combined_sha256": combined.hexdigest(),
        "modules": modules,
    }


def _config_state() -> dict[str, Any]:
    root = settings.project_root
    return {
        "env_file": (root / ".env").exists(),
        "env_example": (root / ".env.example").exists(),
        "compose": (root / "compose.yaml").exists(),
        "password_configured": bool(settings.password),
        "loopback_bind": settings.host in LOOPBACK_HOSTS,
    }


def _stable_id(payload: dict[str, Any]) -> str:
    selected = {
        "os": payload.get("host", {}).get("system"),
        "os_release": payload.get("host", {}).get("release"),
        "machine": payload.get("host", {}).get("machine"),
        "python": payload.get("host", {}).get("python"),
        "image": payload.get("image", {}).get("digest"),
        "init": payload.get("initialization", {}).get("combined_sha256"),
        "git": payload.get("git", {}).get("commit"),
        "volume": payload.get("docker", {}).get("volume", {}).get("name"),
        "schema": payload.get("oracle", {}).get("schema"),
    }
    encoded = json.dumps(selected, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def _collect() -> dict[str, Any]:
    started = time.perf_counter()
    docker_versions, docker_error, _ = timed_probe(_docker_versions, 12)
    docker_versions = docker_versions or {
        "engine_available": False,
        "server_version": None,
        "engine_error": docker_error,
        "compose_version": None,
        "compose_error": docker_error,
    }

    snapshot: dict[str, Any] | None = None
    snapshot_error: str | None = None
    if docker_versions.get("engine_available"):
        snapshot, snapshot_error, _ = timed_probe(docker_state.docker_snapshot, 20, True)

    git_state, git_error, _ = timed_probe(_git_state, 8)
    git_state = git_state or {
        "available": False,
        "branch": None,
        "commit": None,
        "commit_short": None,
        "dirty": None,
        "changed_files": None,
        "error": git_error,
    }
    oracle, oracle_error, _ = timed_probe(_oracle_identity, 12)
    oracle = oracle or {
        "connected": False,
        "version": None,
        "pdb": None,
        "db_name": None,
        "schema": settings.schema,
        "tables": None,
        "error": oracle_error,
    }
    image = _compose_image()
    initialization, init_error, _ = timed_probe(_init_hashes, 8)
    initialization = initialization or {
        "count": 0,
        "combined_sha256": None,
        "modules": [],
        "error": init_error,
    }
    config = _config_state()

    payload: dict[str, Any] = {
        "generated_at": _now(),
        "host": {
            "system": platform.system(),
            "node": platform.node(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "python": sys.version.split()[0],
            "python_implementation": platform.python_implementation(),
            "processor": platform.processor() or None,
        },
        "project": {
            "root": str(settings.project_root),
            "app_name": settings.app_name,
            "app_version": settings.version,
        },
        "image": image,
        "docker": {
            "engine_available": bool(docker_versions.get("engine_available")),
            "server_version": docker_versions.get("server_version"),
            "engine_error": docker_versions.get("engine_error"),
            "compose_version": docker_versions.get("compose_version"),
            "compose_error": docker_versions.get("compose_error"),
            "container": _container_info(snapshot),
            "volume": _volume_info(snapshot),
            "snapshot_error": snapshot_error,
        },
        "oracle": oracle,
        "git": git_state,
        "initialization": initialization,
        "config": config,
        "endpoint": {
            "host": settings.oracle_host,
            "port": settings.oracle_port,
            "service": settings.oracle_service,
            "schema": settings.schema,
        },
    }
    payload["fingerprint_id"] = _stable_id(payload)
    payload["duration_ms"] = int((time.perf_counter() - started) * 1000)
    return payload


def snapshot(force: bool = False) -> dict[str, Any]:
    """Return the environment fingerprint (read-only, cached).

    The payload contains presence flags and hashes only. Secret values from
    ``.env`` are never read into this contract.
    """
    now = time.monotonic()
    with _LOCK:
        cached = _CACHE.get("data")
        if not force and cached is not None and now - float(_CACHE.get("ts") or 0) < _TTL:
            return cached
        data = _collect()
        _CACHE["ts"] = now
        _CACHE["data"] = data
        return data
