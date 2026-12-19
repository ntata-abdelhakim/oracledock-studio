"""Dedicated read-only Oracle connection for the observability center.

Monitoring never uses the demo schema's pool: it connects as the dedicated
least-privilege ``ORACLEDOCK_MONITOR`` user created by the database init
scripts. If no monitoring credentials are configured, or Oracle rejects the
login, every module reports ``UNAVAILABLE`` with an explicit reason instead
of silently falling back to a more privileged account.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

import oracledb

from app.config import settings
from app.db import cell, column_name, rows_as_dicts

_POOL: oracledb.Pool | None = None
_LOCK = threading.Lock()


class MonitorUnavailable(RuntimeError):
    """Raised when the monitoring connection cannot be established."""


def configured() -> bool:
    return bool(settings.monitor_password)


def get_pool() -> oracledb.Pool:
    global _POOL
    if _POOL is not None:
        return _POOL
    with _LOCK:
        if _POOL is None:
            if not configured():
                raise MonitorUnavailable(
                    "MONITOR_SCHEMA_PASSWORD is not configured; set it in .env "
                    "and restart the database so ORACLEDOCK_MONITOR is created"
                )
            try:
                _POOL = oracledb.create_pool(
                    user=settings.monitor_schema,
                    password=settings.monitor_password,
                    dsn=settings.dsn,
                    min=1,
                    max=2,
                    increment=1,
                    getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
                    wait_timeout=10000,
                    timeout=60,
                )
            except Exception as exc:
                raise MonitorUnavailable(_sanitize(exc)) from exc
    return _POOL


def close_pool() -> None:
    global _POOL
    with _LOCK:
        if _POOL is not None:
            try:
                _POOL.close(force=True)
            except Exception:
                pass
            _POOL = None


@contextmanager
def connection() -> Iterator[oracledb.Connection]:
    pool = get_pool()
    conn = pool.acquire()
    try:
        conn.call_timeout = 20000
        yield conn
    finally:
        conn.close()


def _sanitize(exc: BaseException) -> str:
    """Reduce an Oracle error to a safe classification + short message.

    Passwords and full connection strings never leave this function.
    """
    text = str(exc)
    code = getattr(exc, "code", None)
    if code == 1017 or "ORA-01017" in text:
        return "authentication failure (ORA-01017): monitoring credentials rejected"
    if code == 12541 or "ORA-12541" in text or "ORA-12545" in text:
        return "listener/network unreachable (ORA-1254x)"
    if code == 12154 or "ORA-12154" in text:
        return "listener/network unreachable (ORA-12154)"
    if code in (942, 904) or "ORA-00942" in text or "ORA-00904" in text:
        return "insufficient privileges or missing view (ORA-00942/00904)"
    if code == 1031 or "ORA-01031" in text:
        return "insufficient privileges (ORA-01031)"
    if "DPY-" in text or "cannot connect" in text.lower():
        return "network/connectivity failure"
    short = text.splitlines()[0][:200] if text else exc.__class__.__name__
    return f"oracle error ({code or 'unknown'}): {short}"


def classify(exc: BaseException) -> str:
    return _sanitize(exc)


def query(sql_text: str, params: dict[str, Any] | None = None, timeout_ms: int = 20000) -> list[dict[str, Any]]:
    """Run a predefined monitoring query and return rows as dicts."""
    started = time.perf_counter()
    with connection() as conn:
        conn.call_timeout = timeout_ms
        with conn.cursor() as cur:
            cur.arraysize = 200
            cur.execute(sql_text, params or {})
            rows = cur.fetchall()
            names = [column_name(cur.description, i) for i in range(len(cur.description))]
    duration_ms = int((time.perf_counter() - started) * 1000)
    # Oracle returns unquoted column names in upper case. The collector and the
    # API contract use lower-case keys, so normalise here once instead of
    # forcing every predefined query to quote its aliases.
    return [
        {"_duration_ms": duration_ms,
         **{n.lower(): cell(v) for n, v in zip(names, row)}}
        for row in rows
    ]


def ping() -> dict[str, Any]:
    """One-shot connectivity + privilege probe used for connection events."""
    started = time.perf_counter()
    with connection() as conn:
        conn.call_timeout = 15000
        with conn.cursor() as cur:
            cur.execute("SELECT 1 AS ok FROM dual")
            cur.fetchone()
    return {
        "ok": True,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "user": settings.monitor_schema,
    }
