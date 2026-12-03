from __future__ import annotations

import threading
import time
from typing import Any

import oracledb

from app.catalog import list_tables
from app.db import connection


_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_LOCK = threading.Lock()
_TTL = 15.0
_ERROR_TTL = 2.5


def _version(cur: oracledb.Cursor) -> str:
    queries = (
        "SELECT version_full FROM v$instance",
        "SELECT version FROM product_component_version "
        "WHERE product LIKE 'Oracle Database%' FETCH FIRST 1 ROWS ONLY",
    )
    for sql in queries:
        try:
            cur.execute(sql)
            row = cur.fetchone()
            if row and row[0]:
                return str(row[0])
        except oracledb.Error:
            continue
    return "Oracle Database 26ai Free"


def _optional_int(cur: oracledb.Cursor, sql: str) -> int | None:
    try:
        cur.execute(sql)
        row = cur.fetchone()
        return int(row[0]) if row and row[0] is not None else None
    except oracledb.Error:
        return None


def _tablespace_usage(cur: oracledb.Cursor) -> list[dict[str, Any]]:
    try:
        cur.execute("SELECT tablespace_name, bytes, max_bytes FROM user_ts_quotas")
        return [
            {
                "tablespace": str(row[0]),
                "bytes": int(row[1] or 0),
                "max_bytes": int(row[2] or 0),
            }
            for row in cur.fetchall()
        ]
    except oracledb.Error:
        return []


def metrics() -> dict[str, Any]:
    now = time.monotonic()
    cached = _CACHE["data"]
    if cached is not None:
        ttl = _TTL if cached.get("connected") else _ERROR_TTL
        if now - _CACHE["ts"] < ttl:
            return cached

    with _LOCK:
        now = time.monotonic()
        cached = _CACHE["data"]
        if cached is not None:
            ttl = _TTL if cached.get("connected") else _ERROR_TTL
            if now - _CACHE["ts"] < ttl:
                return cached
        return _collect(now)


def _collect(now: float) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        with connection() as conn:
            with conn.cursor() as cur:
                cur.call_timeout = 20000
                version = _version(cur)
                cur.execute("SELECT NVL(SUM(bytes), 0) FROM user_segments")
                schema_size = int(cur.fetchone()[0] or 0)
                active_sessions = _optional_int(
                    cur, "SELECT COUNT(*) FROM v$session WHERE type = 'USER'"
                )
                quota = _tablespace_usage(cur)
        tables = list_tables()
        data = {
            "connected": True,
            "version": version,
            "schema": _schema(),
            "tables": tables,
            "total_rows": sum((table.get("rows") or 0) for table in tables),
            "schema_size_bytes": schema_size,
            "active_sessions": active_sessions,
            "quota": quota,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": None,
        }
    except Exception as exc:
        data = {
            "connected": False,
            "version": None,
            "schema": _schema(),
            "tables": [],
            "total_rows": 0,
            "schema_size_bytes": 0,
            "active_sessions": None,
            "quota": [],
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": _clean_error(exc),
        }

    _CACHE["ts"] = now
    _CACHE["data"] = data
    return data


def _schema() -> str:
    from app.config import settings

    return settings.schema


def _clean_error(exc: Exception) -> str:
    text = str(exc).strip().splitlines()
    return text[0][:500] if text else exc.__class__.__name__
