from __future__ import annotations

import time
from typing import Any

import oracledb

from app import store
from app.db import columns, connection, rows_as_dicts, cell
from app.sql_guard import validate_select


class SqlExecutionError(RuntimeError):
    pass


def _clean_error(exc: Exception) -> str:
    text = str(exc).strip().splitlines()
    if not text:
        return exc.__class__.__name__
    return " ".join(line.strip() for line in text[:3])[:1000]


def run_select(sql_text: str, max_rows: int = 200) -> dict[str, Any]:
    validated = validate_select(sql_text)
    started = time.perf_counter()
    data: list[dict[str, Any]] = []
    meta: list[dict[str, str]] = []
    truncated = False
    try:
        with connection() as conn:
            try:
                conn.rollback()
                with conn.cursor() as cur:
                    cur.call_timeout = 30000
                    cur.execute("SET TRANSACTION READ ONLY")
                    cur.execute(validated)
                    fetched = cur.fetchmany(max_rows + 1)
                    truncated = len(fetched) > max_rows
                    fetched = fetched[:max_rows]
                    data = rows_as_dicts(cur, fetched)
                    meta = columns(cur.description or [])
            finally:
                conn.rollback()
    except oracledb.Error as exc:
        message = _clean_error(exc)
        store.add_query(validated, int((time.perf_counter() - started) * 1000), 0, "error", message)
        raise SqlExecutionError(message) from exc
    except Exception as exc:
        message = _clean_error(exc)
        store.add_query(validated, int((time.perf_counter() - started) * 1000), 0, "error", message)
        raise SqlExecutionError(message) from exc

    duration_ms = int((time.perf_counter() - started) * 1000)
    store.add_query(validated, duration_ms, len(data), "ok", None)
    return {
        "sql": validated,
        "columns": meta,
        "rows": data,
        "row_count": len(data),
        "truncated": truncated,
        "duration_ms": duration_ms,
        "max_rows": max_rows,
    }
