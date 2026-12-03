from __future__ import annotations

import base64
import math
import threading
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Iterator

import oracledb

from app.config import settings


_POOL: oracledb.Pool | None = None
_LOCK = threading.Lock()


class DatabaseUnavailable(RuntimeError):
    pass


def get_pool() -> oracledb.Pool:
    global _POOL
    if _POOL is not None:
        return _POOL
    with _LOCK:
        if _POOL is None:
            if not settings.password:
                raise DatabaseUnavailable(
                    "DEMO_SCHEMA_PASSWORD is not configured; copy .env.example to .env"
                )
            _POOL = oracledb.create_pool(
                user=settings.schema,
                password=settings.password,
                dsn=settings.dsn,
                min=2,
                max=6,
                increment=1,
                getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
                wait_timeout=15000,
                timeout=120,
            )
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
        conn.call_timeout = 30000
        yield conn
    finally:
        conn.close()


def cell(value: Any, max_text: int = 4000) -> Any:
    if value is None:
        return None
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, oracledb.LOB):
        data = value.read()
        if isinstance(data, bytes):
            return base64.b64encode(data[: max_text // 2]).decode("ascii")
        return str(data)[:max_text]
    if isinstance(value, bytes):
        return base64.b64encode(value[: max_text // 2]).decode("ascii")
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, str):
        return value[:max_text]
    return value


def column_name(description: Any, index: int) -> str:
    return str(description[index][0])


def column_type(description: Any, index: int) -> str:
    raw = description[index][1]
    name = getattr(raw, "name", None)
    text = str(name if name else raw)
    text = text.replace("DB_TYPE_", "").replace("<DbType ", "").rstrip(">")
    return text.strip().lower()


def columns(description: Any) -> list[dict[str, str]]:
    return [
        {"name": column_name(description, i), "type": column_type(description, i)}
        for i in range(len(description))
    ]


def rows_as_dicts(cursor: oracledb.Cursor, rows: list[Any]) -> list[dict[str, Any]]:
    names = [column_name(cursor.description, i) for i in range(len(cursor.description))]
    return [
        {name: cell(value) for name, value in zip(names, row)}
        for row in rows
    ]


def fetch_all(sql_text: str, params: dict[str, Any] | None = None, max_rows: int | None = None) -> dict[str, Any]:
    import time as time_module

    started = time_module.perf_counter()
    with connection() as conn:
        with conn.cursor() as cur:
            cur.arraysize = min(max_rows or 100, 500)
            cur.execute(sql_text, params or {})
            if max_rows:
                rows = cur.fetchmany(max_rows + 1)
                truncated = len(rows) > max_rows
                rows = rows[:max_rows]
            else:
                rows = cur.fetchall()
                truncated = False
            data = rows_as_dicts(cur, rows)
            meta = columns(cur.description or [])
    duration_ms = int((time_module.perf_counter() - started) * 1000)
    return {
        "columns": meta,
        "rows": data,
        "row_count": len(data),
        "truncated": truncated,
        "duration_ms": duration_ms,
    }


def ping() -> dict[str, Any]:
    import time as time_module

    started = time_module.perf_counter()
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 AS ok FROM dual")
            cur.fetchone()
    return {
        "ok": True,
        "latency_ms": int((time_module.perf_counter() - started) * 1000),
        "dsn": settings.dsn,
        "schema": settings.schema,
    }
