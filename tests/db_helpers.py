"""Shared helpers for the OracleDock Studio test suite.

All database access uses python-oracledb in thin mode (no Oracle Client),
so the tests run anywhere Python 3.9+ is available.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import oracledb

PROJECT_ROOT = Path(__file__).resolve().parents[1]

HOST = os.environ.get("ORACLE_HOST", "127.0.0.1")
PORT = int(os.environ.get("ORACLE_PORT", "1521"))
SERVICE = os.environ.get("ORACLE_SERVICE", "FREEPDB1")
DEMO_SCHEMA = os.environ.get("DEMO_SCHEMA", "ORACLEDOCK_DEMO")
CONTAINER_NAME = os.environ.get("ORACLEDOCK_CONTAINER", "oracledock-oracle")
VOLUME_NAME = os.environ.get("ORACLEDOCK_VOLUME", "oracledock_oracle_data")
COMPOSE_SERVICE = os.environ.get("ORACLEDOCK_SERVICE", "oracle-free")

DEFAULT_TIMEOUT = int(os.environ.get("ORACLEDOCK_TEST_TIMEOUT", "1200"))


def require_password() -> str:
    password = os.environ.get("DEMO_SCHEMA_PASSWORD")
    if not password:
        raise RuntimeError(
            "DEMO_SCHEMA_PASSWORD is not set. Run the tests through "
            "scripts/test.ps1, or load .env into the environment first."
        )
    return password


def dsn() -> str:
    return f"{HOST}:{PORT}/{SERVICE}"


def connect(retries: int = 1, delay_seconds: int = 5):
    """Open a connection, optionally retrying transient startup failures."""
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            return oracledb.connect(
                user=DEMO_SCHEMA,
                password=require_password(),
                dsn=dsn(),
            )
        except oracledb.Error as exc:  # pragma: no cover - depends on live DB
            last_error = exc
            if attempt == retries:
                raise
            time.sleep(delay_seconds)
    raise last_error  # pragma: no cover


def docker_available() -> bool:
    return shutil.which("docker") is not None


def docker(*args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", *args],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def compose(*args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return docker("compose", *args, timeout=timeout)


def container_health() -> str:
    result = docker("inspect", CONTAINER_NAME, "--format", "{{.State.Health.Status}}")
    if result.returncode != 0:
        return "missing"
    return result.stdout.strip() or "unknown"


def container_state() -> dict:
    result = docker("inspect", CONTAINER_NAME)
    if result.returncode != 0:
        return {}
    parsed = json.loads(result.stdout)
    return parsed[0] if parsed else {}


def wait_for_health(timeout_seconds: int = DEFAULT_TIMEOUT, interval_seconds: int = 5) -> str:
    deadline = time.monotonic() + timeout_seconds
    last = None
    while time.monotonic() < deadline:
        current = container_health()
        if current != last:
            print(f"[health] {current}")
            last = current
        if current == "healthy":
            return current
        if current in {"missing", "exited", "dead"}:
            return current
        time.sleep(interval_seconds)
    return container_health()


def require_healthy(container: str = CONTAINER_NAME) -> None:
    health = container_health()
    if health != "healthy":
        raise RuntimeError(
            f"container {container} is not healthy (health={health}); "
            "start it with scripts/start.ps1 first"
        )


def parse_kv_line(text: str, prefix: str) -> dict:
    """Extract a `PREFIX key=value key=value` line from command output."""
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(prefix):
            continue
        parts = line.split()
        parsed = {}
        for part in parts[1:]:
            if "=" in part:
                key, value = part.split("=", 1)
                parsed[key] = value
        return parsed
    return {}


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}
