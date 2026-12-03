from __future__ import annotations

import re
import shutil
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timezone
from typing import Any, Callable

import oracledb

from app import backups, db, docker_state
from app.config import settings


DISK_WARN_GB = 10.0
DISK_FAIL_GB = 1.0
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
STATUS_ORDER = {"pass": 1, "unknown": 2, "warn": 3, "fail": 4}

_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_LOCK = threading.Lock()
_TTL = 15.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_error(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return text[0][:300] if text else exc.__class__.__name__


def timed_probe(
    fn: Callable[..., Any], timeout: float, *args: Any, **kwargs: Any
) -> tuple[Any, str | None, int]:
    """Run a read-only probe with a hard wall-clock bound.

    The worker thread is not awaited after a timeout. Every probe used here
    already has its own network/process timeout, so the thread drains quickly
    without mutating state.
    """
    started = time.perf_counter()
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(fn, *args, **kwargs)
    error: str | None = None
    value: Any = None
    try:
        value = future.result(timeout=timeout)
    except FutureTimeout:
        error = f"timed out after {timeout:g}s"
    except Exception as exc:  # noqa: BLE001 - health must never raise
        error = _clean_error(exc)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return value, error, int((time.perf_counter() - started) * 1000)


def _listener_probe() -> dict[str, Any]:
    started = time.perf_counter()
    host = settings.oracle_host
    port = settings.oracle_port
    try:
        with socket.create_connection((host, port), timeout=3):
            return {
                "open": True,
                "host": host,
                "port": port,
                "error": None,
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
    except OSError as exc:
        return {
            "open": False,
            "host": host,
            "port": port,
            "error": _clean_error(exc),
            "latency_ms": int((time.perf_counter() - started) * 1000),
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


def _database_probe() -> dict[str, Any]:
    """Read-only connection, PDB and schema probe.

    This intentionally uses the application pool so it exercises the same
    path as the rest of the console.
    """
    started = time.perf_counter()
    try:
        with db.connection() as conn:
            with conn.cursor() as cur:
                cur.call_timeout = 5000
                cur.execute(
                    "SELECT SYS_CONTEXT('USERENV','CON_NAME'), "
                    "SYS_CONTEXT('USERENV','DB_NAME') FROM dual"
                )
                row = cur.fetchone()
                con_name = str(row[0]) if row and row[0] else None
                db_name = str(row[1]) if row and row[1] else None
                version = _oracle_version(cur)
                cur.execute(
                    "SELECT COUNT(*) FROM all_tables WHERE owner = :owner",
                    owner=settings.schema,
                )
                tables = int(cur.fetchone()[0] or 0)
        return {
            "connected": True,
            "pdb": con_name,
            "db_name": db_name,
            "version": version,
            "tables": tables,
            "schema": settings.schema,
            "error": None,
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    except Exception as exc:  # noqa: BLE001 - reported as a failed check
        return {
            "connected": False,
            "pdb": None,
            "db_name": None,
            "version": None,
            "tables": None,
            "schema": settings.schema,
            "error": _clean_error(exc),
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }


def _disk_usage() -> dict[str, Any]:
    usage = shutil.disk_usage(str(settings.project_root))
    return {
        "free_bytes": usage.free,
        "total_bytes": usage.total,
        "free_gb": round(usage.free / (1024**3), 2),
    }


def _backup_inventory() -> dict[str, Any]:
    """Inspect dumps without creating directories or writing sidecars."""
    return backups.inspect_dumps(create=False)


def _config_state() -> dict[str, Any]:
    root = settings.project_root
    compose = root / "compose.yaml"
    compose_text = ""
    if compose.exists():
        try:
            compose_text = compose.read_text(encoding="utf-8", errors="replace")
        except OSError:
            compose_text = ""
    return {
        "env_file": (root / ".env").exists(),
        "env_example": (root / ".env.example").exists(),
        "password_configured": bool(settings.password),
        "loopback_bind": settings.host in LOOPBACK_HOSTS,
        "digest_pinned": "@sha256:" in compose_text,
    }


def _check(
    check_id: str,
    label: str,
    status: str,
    detail: str,
    source: str,
    duration_ms: int | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "label": label,
        "status": status,
        "detail": detail,
        "source": source,
        "duration_ms": duration_ms,
        "checked_at": _now(),
        "data": data or {},
    }


def _container_check(engine: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if not engine.get("available"):
        return _check(
            "container",
            "Oracle container",
            "unknown",
            "Docker engine is unavailable, so container state cannot be determined",
            "docker inspect",
        )
    if not snapshot:
        return _check(
            "container",
            "Oracle container",
            "unknown",
            "Container snapshot is unavailable",
            "docker inspect",
        )
    container = snapshot.get("container") or {}
    status = str(container.get("status") or "unknown")
    health = str(container.get("health") or "unknown")
    name = container.get("name") or settings.container_name
    if not container.get("exists"):
        return _check(
            "container",
            "Oracle container",
            "fail",
            f"{name} does not exist",
            "docker inspect",
            snapshot.get("latency_ms"),
            {"name": name, "status": status, "health": health},
        )
    if status == "running" and health == "healthy":
        return _check(
            "container",
            "Oracle container",
            "pass",
            f"{name} is running and healthy",
            "docker inspect",
            snapshot.get("latency_ms"),
            {"name": name, "status": status, "health": health},
        )
    if status == "running" and health == "starting":
        return _check(
            "container",
            "Oracle container",
            "warn",
            f"{name} is running; health probe is still starting",
            "docker inspect",
            snapshot.get("latency_ms"),
            {"name": name, "status": status, "health": health},
        )
    if status == "running" and health == "unhealthy":
        return _check(
            "container",
            "Oracle container",
            "fail",
            f"{name} is running but reports unhealthy",
            "docker inspect",
            snapshot.get("latency_ms"),
            {"name": name, "status": status, "health": health},
        )
    if status == "running":
        return _check(
            "container",
            "Oracle container",
            "pass",
            f"{name} is running (health: {health})",
            "docker inspect",
            snapshot.get("latency_ms"),
            {"name": name, "status": status, "health": health},
        )
    if status == "restarting":
        return _check(
            "container",
            "Oracle container",
            "warn",
            f"{name} is restarting",
            "docker inspect",
            snapshot.get("latency_ms"),
            {"name": name, "status": status, "health": health},
        )
    return _check(
        "container",
        "Oracle container",
        "fail",
        f"{name} is not running (status: {status})",
        "docker inspect",
        snapshot.get("latency_ms"),
        {"name": name, "status": status, "health": health},
    )


def _volume_check(engine: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if not engine.get("available"):
        return _check(
            "volume",
            "Persistent volume",
            "unknown",
            "Docker engine is unavailable, so volume state cannot be determined",
            "docker volume inspect",
        )
    if not snapshot:
        return _check(
            "volume",
            "Persistent volume",
            "unknown",
            "Volume snapshot is unavailable",
            "docker volume inspect",
        )
    volume = snapshot.get("volume") or {}
    name = volume.get("name") or settings.volume_name
    if volume.get("exists"):
        return _check(
            "volume",
            "Persistent volume",
            "pass",
            f"{name} exists",
            "docker volume inspect",
            snapshot.get("latency_ms"),
            {"name": name, "mountpoint": volume.get("mountpoint")},
        )
    return _check(
        "volume",
        "Persistent volume",
        "fail",
        f"{name} is missing",
        "docker volume inspect",
        snapshot.get("latency_ms"),
        {"name": name},
    )


def _listener_check(probe: dict[str, Any] | None, error: str | None) -> dict[str, Any]:
    if error:
        return _check(
            "oracle_listener",
            "Oracle listener",
            "unknown",
            f"Listener probe {error}",
            f"tcp {settings.oracle_host}:{settings.oracle_port}",
        )
    if not probe:
        return _check(
            "oracle_listener",
            "Oracle listener",
            "unknown",
            "Listener probe returned no result",
            f"tcp {settings.oracle_host}:{settings.oracle_port}",
        )
    if probe.get("open"):
        return _check(
            "oracle_listener",
            "Oracle listener",
            "pass",
            f"TCP {settings.oracle_host}:{settings.oracle_port} accepts connections",
            f"tcp {settings.oracle_host}:{settings.oracle_port}",
            probe.get("latency_ms"),
        )
    return _check(
        "oracle_listener",
        "Oracle listener",
        "fail",
        f"TCP {settings.oracle_host}:{settings.oracle_port} is unreachable: "
        f"{probe.get('error') or 'connection failed'}",
        f"tcp {settings.oracle_host}:{settings.oracle_port}",
        probe.get("latency_ms"),
    )


def _database_check(probe: dict[str, Any] | None, error: str | None) -> dict[str, Any]:
    if error:
        return _check(
            "database",
            "Database connection",
            "unknown",
            f"Database probe {error}",
            "python-oracledb",
        )
    if not probe:
        return _check(
            "database",
            "Database connection",
            "unknown",
            "Database probe returned no result",
            "python-oracledb",
        )
    if probe.get("connected"):
        pdb = probe.get("pdb") or "unknown PDB"
        return _check(
            "database",
            "Database connection",
            "pass",
            f"Connected as {probe.get('schema')} in {pdb} ({probe.get('latency_ms')} ms)",
            "python-oracledb",
            probe.get("latency_ms"),
            {
                "pdb": probe.get("pdb"),
                "db_name": probe.get("db_name"),
                "version": probe.get("version"),
                "schema": probe.get("schema"),
            },
        )
    return _check(
        "database",
        "Database connection",
        "fail",
        f"Connection failed: {probe.get('error') or 'unknown error'}",
        "python-oracledb",
        probe.get("latency_ms"),
        {"pdb": probe.get("pdb"), "schema": probe.get("schema")},
    )


def _pdb_check(probe: dict[str, Any] | None, error: str | None) -> dict[str, Any]:
    if error or not probe or not probe.get("connected"):
        return _check(
            "pdb",
            "PDB context",
            "unknown",
            "PDB cannot be checked while the database is unavailable",
            "sys_context",
        )
    pdb = probe.get("pdb")
    expected = settings.oracle_service
    if pdb and pdb.upper() == expected.upper():
        return _check(
            "pdb",
            "PDB context",
            "pass",
            f"Connected to expected PDB {pdb}",
            "sys_context",
            probe.get("latency_ms"),
            {"pdb": pdb, "expected": expected},
        )
    return _check(
        "pdb",
        "PDB context",
        "warn",
        f"Connected to {pdb or 'unknown'}; expected {expected}",
        "sys_context",
        probe.get("latency_ms"),
        {"pdb": pdb, "expected": expected},
    )


def _schema_check(probe: dict[str, Any] | None, error: str | None) -> dict[str, Any]:
    if error or not probe or not probe.get("connected"):
        return _check(
            "schema",
            "Application schema",
            "unknown",
            "Schema cannot be inspected while the database is unavailable",
            "all_tables",
        )
    tables = int(probe.get("tables") or 0)
    if tables >= 5:
        return _check(
            "schema",
            "Application schema",
            "pass",
            f"{tables} tables visible to {probe.get('schema')}",
            "all_tables",
            probe.get("latency_ms"),
            {"tables": tables, "schema": probe.get("schema")},
        )
    if tables > 0:
        return _check(
            "schema",
            "Application schema",
            "warn",
            f"Only {tables} table(s) visible to {probe.get('schema')}",
            "all_tables",
            probe.get("latency_ms"),
            {"tables": tables, "schema": probe.get("schema")},
        )
    return _check(
        "schema",
        "Application schema",
        "fail",
        f"No tables visible to {probe.get('schema')}",
        "all_tables",
        probe.get("latency_ms"),
        {"tables": tables, "schema": probe.get("schema")},
    )


def _disk_check(usage: dict[str, Any] | None, error: str | None) -> dict[str, Any]:
    if error or not usage:
        return _check(
            "disk",
            "Disk headroom",
            "unknown",
            f"Disk probe {error or 'returned no result'}",
            "shutil.disk_usage",
        )
    free_gb = float(usage.get("free_gb") or 0)
    if free_gb >= DISK_WARN_GB:
        status = "pass"
        detail = f"{free_gb:.2f} GB free"
    elif free_gb >= DISK_FAIL_GB:
        status = "warn"
        detail = f"{free_gb:.2f} GB free; below the {DISK_WARN_GB:g} GB warning threshold"
    else:
        status = "fail"
        detail = f"{free_gb:.2f} GB free; below the {DISK_FAIL_GB:g} GB minimum"
    return _check(
        "disk",
        "Disk headroom",
        status,
        detail,
        "shutil.disk_usage",
        data={
            "free_gb": free_gb,
            "total_bytes": usage.get("total_bytes"),
            "warn_below_gb": DISK_WARN_GB,
            "fail_below_gb": DISK_FAIL_GB,
        },
    )


def _backup_check(inventory: dict[str, Any] | None, error: str | None) -> dict[str, Any]:
    if error or not inventory:
        return _check(
            "backup_inventory",
            "Backup inventory",
            "unknown",
            f"Backup probe {error or 'returned no result'}",
            "backups/*.dmp",
        )
    if not inventory.get("exists"):
        return _check(
            "backup_inventory",
            "Backup inventory",
            "warn",
            "Backups directory has not been created yet",
            "backups/*.dmp",
            data={"count": 0},
        )
    dumps = inventory.get("dumps") or []
    if not dumps:
        return _check(
            "backup_inventory",
            "Backup inventory",
            "warn",
            "No Data Pump dumps found",
            "backups/*.dmp",
            data={"count": 0},
        )
    latest = dumps[0]
    count = len(dumps)
    checksum = latest.get("checksum")
    verified = latest.get("checksum_verified")
    if checksum and verified is True:
        return _check(
            "backup_inventory",
            "Backup inventory",
            "pass",
            f"{count} dump(s); latest SHA-256 matches its sidecar",
            "backups/*.dmp",
            data={"count": count, "latest": latest.get("name")},
        )
    if checksum and verified is False:
        return _check(
            "backup_inventory",
            "Backup inventory",
            "fail",
            f"{count} dump(s); latest SHA-256 does not match its sidecar",
            "backups/*.dmp",
            data={"count": count, "latest": latest.get("name")},
        )
    if checksum:
        return _check(
            "backup_inventory",
            "Backup inventory",
            "warn",
            f"{count} dump(s); latest checksum could not be re-verified",
            "backups/*.dmp",
            data={"count": count, "latest": latest.get("name")},
        )
    return _check(
        "backup_inventory",
        "Backup inventory",
        "warn",
        f"{count} dump(s); latest has no SHA-256 sidecar",
        "backups/*.dmp",
        data={"count": count, "latest": latest.get("name")},
    )


def _config_check(state: dict[str, Any] | None, error: str | None) -> dict[str, Any]:
    if error or not state:
        return _check(
            "configuration",
            "Runtime configuration",
            "unknown",
            f"Configuration probe {error or 'returned no result'}",
            "project files",
        )
    missing = []
    if not state.get("env_file"):
        missing.append(".env")
    if not state.get("password_configured"):
        missing.append("DEMO_SCHEMA_PASSWORD")
    if not state.get("env_example"):
        missing.append(".env.example")
    if not state.get("loopback_bind"):
        missing.append("loopback bind")
    if not state.get("digest_pinned"):
        missing.append("pinned image digest")
    if missing:
        return _check(
            "configuration",
            "Runtime configuration",
            "warn",
            "Review: " + ", ".join(missing),
            "project files",
            data={"digest_pinned": bool(state.get("digest_pinned"))},
        )
    return _check(
        "configuration",
        "Runtime configuration",
        "pass",
        ".env present, password configured, console bound to loopback",
        "project files",
        data={"digest_pinned": bool(state.get("digest_pinned"))},
    )


def _console_check(state: dict[str, Any] | None) -> dict[str, Any]:
    loopback = bool(state and state.get("loopback_bind"))
    return _check(
        "console",
        "Console availability",
        "pass" if loopback else "warn",
        "FastAPI console answered on loopback"
        if loopback
        else "Console is configured on a non-loopback host",
        "in-process",
    )


def _overall(checks: list[dict[str, Any]]) -> str:
    if not checks:
        return "unknown"
    return max(checks, key=lambda item: STATUS_ORDER.get(item["status"], 0))["status"]


def _collect() -> dict[str, Any]:
    started = time.perf_counter()
    engine, engine_error, engine_ms = timed_probe(docker_state.engine_probe, 8)
    engine = engine or {"available": False, "server_version": None, "error": engine_error}

    snapshot: dict[str, Any] | None = None
    snapshot_error: str | None = None
    if engine.get("available"):
        snapshot, snapshot_error, _ = timed_probe(docker_state.docker_snapshot, 20, True)

    listener, listener_error, _ = timed_probe(_listener_probe, 5)
    database, database_error, _ = timed_probe(_database_probe, 12)
    disk, disk_error, _ = timed_probe(_disk_usage, 5)
    inventory, inventory_error, _ = timed_probe(_backup_inventory, 5)
    config, config_error, _ = timed_probe(_config_state, 5)

    engine_detail = (
        f"Docker server {engine.get('server_version')} is reachable"
        if engine.get("available")
        else f"Docker engine unavailable: {engine.get('error') or engine_error or 'unknown error'}"
    )
    checks = [
        _check(
            "docker_engine",
            "Docker engine",
            "pass" if engine.get("available") else "unknown",
            engine_detail,
            "docker version",
            engine_ms,
            {"server_version": engine.get("server_version")},
        ),
        _container_check(engine, snapshot),
        _volume_check(engine, snapshot),
        _listener_check(listener, listener_error),
        _database_check(database, database_error),
        _pdb_check(database, database_error),
        _schema_check(database, database_error),
        _disk_check(disk, disk_error),
        _backup_check(inventory, inventory_error),
        _config_check(config, config_error),
        _console_check(config),
    ]
    if snapshot_error:
        for item in checks:
            if item["id"] in {"container", "volume"} and item["status"] != "unknown":
                item["detail"] = f"{item['detail']} (snapshot: {snapshot_error})"

    summary = {
        status: sum(1 for item in checks if item["status"] == status)
        for status in ("pass", "warn", "fail", "unknown")
    }
    summary["total"] = len(checks)
    return {
        "generated_at": _now(),
        "overall": _overall(checks),
        "summary": summary,
        "checks": checks,
        "environment": {
            "docker_available": bool(engine.get("available")),
            "docker_server_version": engine.get("server_version"),
            "database_connected": bool(database and database.get("connected")),
            "database_pdb": (database or {}).get("pdb"),
            "database_version": (database or {}).get("version"),
            "schema": settings.schema,
        },
        "duration_ms": int((time.perf_counter() - started) * 1000),
    }


def snapshot(force: bool = False) -> dict[str, Any]:
    """Return the current component health snapshot (read-only, cached)."""
    now = time.monotonic()
    with _LOCK:
        cached = _CACHE.get("data")
        if not force and cached is not None and now - float(_CACHE.get("ts") or 0) < _TTL:
            return cached
        data = _collect()
        _CACHE["ts"] = now
        _CACHE["data"] = data
        return data
