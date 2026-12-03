from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from app.config import settings


DB_PATH = settings.data_dir / "studio.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_LOCK = threading.Lock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db() -> None:
    with _LOCK, _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                params TEXT NOT NULL,
                status TEXT NOT NULL,
                exit_code INTEGER,
                output TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                error TEXT,
                result TEXT
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS query_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                sql_text TEXT NOT NULL,
                duration_ms INTEGER NOT NULL,
                row_count INTEGER NOT NULL,
                status TEXT NOT NULL,
                error TEXT
            );
            """
        )
        columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
        if "result" not in columns:
            conn.execute("ALTER TABLE jobs ADD COLUMN result TEXT")
        conn.execute(
            "UPDATE jobs SET status='interrupted', finished_at=?, error='server restarted' "
            "WHERE status IN ('queued','running')",
            (now(),),
        )
        conn.execute(
            "DELETE FROM audit_events WHERE id NOT IN "
            "(SELECT id FROM audit_events ORDER BY id DESC LIMIT 500)"
        )
        conn.execute(
            "DELETE FROM query_history WHERE id NOT IN "
            "(SELECT id FROM query_history ORDER BY id DESC LIMIT 200)"
        )
        conn.execute(
            "DELETE FROM jobs WHERE id NOT IN (SELECT id FROM jobs ORDER BY created_at DESC LIMIT 100)"
        )


def create_job(kind: str, params: dict[str, Any]) -> dict[str, Any]:
    job_id = uuid.uuid4().hex[:12]
    created = now()
    with _LOCK, _connect() as conn:
        conn.execute(
            "INSERT INTO jobs (id, kind, params, status, created_at) VALUES (?, ?, ?, 'queued', ?)",
            (job_id, kind, json.dumps(params), created),
        )
    return get_job(job_id) or {}


def get_job(job_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job_row(row) if row else None


def list_jobs(limit: int = 20, kind: str | None = None) -> list[dict[str, Any]]:
    query = "SELECT * FROM jobs"
    args: list[Any] = []
    if kind:
        query += " WHERE kind = ?"
        args.append(kind)
    query += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    with _connect() as conn:
        rows = conn.execute(query, args).fetchall()
    return [_job_row(row) for row in rows]


def _job_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["params"] = json.loads(data.get("params") or "{}")
    raw_result = data.get("result")
    if isinstance(raw_result, str) and raw_result:
        try:
            parsed = json.loads(raw_result)
        except ValueError:
            parsed = None
        data["result"] = parsed if isinstance(parsed, dict) else None
    elif raw_result is None:
        data["result"] = None
    return data


def update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    if "result" in fields and fields["result"] is not None and not isinstance(
        fields["result"], str
    ):
        fields["result"] = json.dumps(fields["result"])
    columns = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values()) + [job_id]
    with _LOCK, _connect() as conn:
        conn.execute(f"UPDATE jobs SET {columns} WHERE id = ?", values)


def add_audit(action: str, status: str, detail: str = "") -> None:
    with _LOCK, _connect() as conn:
        conn.execute(
            "INSERT INTO audit_events (ts, action, status, detail) VALUES (?, ?, ?, ?)",
            (now(), action, status, detail[:2000]),
        )


def list_audit(limit: int = 30) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


def add_query(sql_text: str, duration_ms: int, row_count: int, status: str, error: str | None) -> None:
    with _LOCK, _connect() as conn:
        conn.execute(
            "INSERT INTO query_history (ts, sql_text, duration_ms, row_count, status, error) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (now(), sql_text[:8000], duration_ms, row_count, status, (error or "")[:2000] or None),
        )


def list_queries(limit: int = 30) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM query_history ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]
