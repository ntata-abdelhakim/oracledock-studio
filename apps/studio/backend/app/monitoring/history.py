"""SQLite persistence for the observability center.

Tables live in the same ``studio.db`` as the rest of the console. Schema is
created lazily and idempotently so existing databases migrate forward
without a version table. All timestamps are UTC ISO-8601.

Retention: snapshots older than ``monitor_retention_days`` (default 7) are
pruned by the collector; the tables themselves are bounded by that window.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from app import store

_LOCK = threading.Lock()
_SCHEMA_READY = False

DEFAULT_SETTINGS: dict[str, Any] = {
    # Collection intervals (seconds). Health/sessions/resources/connections
    # share the fast cadence; tablespaces and long queries are slower.
    "interval_health": 30,
    "interval_sessions": 30,
    "interval_resources": 30,
    "interval_tablespaces": 60,
    "interval_invalid_objects": 300,
    "interval_long_queries": 30,
    # Thresholds
    "ts_warn_pct": 75.0,
    "ts_crit_pct": 90.0,
    "session_warn_active": 50,
    "long_query_warn_seconds": 60,
    "long_query_crit_seconds": 300,
    "container_mem_crit_pct": 90.0,
    "connection_fail_warn": 3,
    # Retention / history
    "retention_days": 7,
    # Sampling caps
    "max_session_rows": 500,
    "max_invalid_rows": 2000,
}

INTERVAL_KEYS = (
    "interval_health",
    "interval_sessions",
    "interval_resources",
    "interval_tablespaces",
    "interval_invalid_objects",
    "interval_long_queries",
)
THRESHOLD_KEYS = (
    "ts_warn_pct",
    "ts_crit_pct",
    "session_warn_active",
    "long_query_warn_seconds",
    "long_query_crit_seconds",
    "container_mem_crit_pct",
    "connection_fail_warn",
    "retention_days",
    "max_session_rows",
    "max_invalid_rows",
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(store.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _ensure_schema() -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    with _LOCK, _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS monitor_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                module TEXT NOT NULL,
                status TEXT NOT NULL,
                data TEXT NOT NULL DEFAULT '{}',
                error TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_monitor_snapshots_ts
                ON monitor_snapshots (ts);
            CREATE INDEX IF NOT EXISTS idx_monitor_snapshots_module_ts
                ON monitor_snapshots (module, ts);

            CREATE TABLE IF NOT EXISTS monitor_samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                metric TEXT NOT NULL,
                value REAL,
                dims TEXT NOT NULL DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_monitor_samples_metric_ts
                ON monitor_samples (metric, ts);

            CREATE TABLE IF NOT EXISTS monitor_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dedupe_key TEXT NOT NULL UNIQUE,
                rule TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                subject TEXT NOT NULL DEFAULT '',
                state TEXT NOT NULL DEFAULT 'OPEN',
                measurement TEXT NOT NULL DEFAULT '{}',
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                resolved_at TEXT,
                acknowledged_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_monitor_alerts_state
                ON monitor_alerts (state, severity);

            CREATE TABLE IF NOT EXISTS monitor_alert_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alert_id INTEGER NOT NULL,
                ts TEXT NOT NULL,
                event TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_monitor_alert_events_alert
                ON monitor_alert_events (alert_id, ts);

            CREATE TABLE IF NOT EXISTS monitor_connection_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                ok INTEGER NOT NULL,
                classification TEXT NOT NULL DEFAULT '',
                latency_ms INTEGER,
                detail TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_monitor_conn_ts
                ON monitor_connection_events (ts);

            CREATE TABLE IF NOT EXISTS monitor_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS monitor_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        _SCHEMA_READY = True


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def get_settings() -> dict[str, Any]:
    _ensure_schema()
    merged = dict(DEFAULT_SETTINGS)
    with _connect() as conn:
        for row in conn.execute("SELECT key, value FROM monitor_settings"):
            try:
                merged[row["key"]] = json.loads(row["value"])
            except (json.JSONDecodeError, TypeError):
                pass
    return merged


def update_settings(patch: dict[str, Any]) -> dict[str, Any]:
    _ensure_schema()
    allowed = set(INTERVAL_KEYS) | set(THRESHOLD_KEYS)
    with _LOCK, _connect() as conn:
        for key, value in patch.items():
            if key not in allowed:
                continue
            if key in INTERVAL_KEYS:
                try:
                    value = max(5, int(value))
                except (TypeError, ValueError):
                    continue
            elif key == "retention_days":
                try:
                    value = max(1, min(90, int(value)))
                except (TypeError, ValueError):
                    continue
            else:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    continue
            conn.execute(
                "INSERT INTO monitor_settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
    return get_settings()


# ---------------------------------------------------------------------------
# Snapshots / samples
# ---------------------------------------------------------------------------
def record_snapshot(module: str, status: str, data: dict[str, Any], error: str | None = None) -> int:
    _ensure_schema()
    ts = now()
    with _LOCK, _connect() as conn:
        cur = conn.execute(
            "INSERT INTO monitor_snapshots (ts, module, status, data, error) "
            "VALUES (?, ?, ?, ?, ?)",
            (ts, module, status, json.dumps(data, default=str)[:200_000], error),
        )
        return int(cur.lastrowid or 0)


def record_sample(ts: str, metric: str, value: float | None, dims: dict[str, Any] | None = None) -> None:
    _ensure_schema()
    with _LOCK, _connect() as conn:
        conn.execute(
            "INSERT INTO monitor_samples (ts, metric, value, dims) VALUES (?, ?, ?, ?)",
            (ts, metric, value, json.dumps(dims or {}, default=str)),
        )


def latest_snapshot(module: str) -> dict[str, Any] | None:
    _ensure_schema()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM monitor_snapshots WHERE module = ? "
            "ORDER BY id DESC LIMIT 1",
            (module,),
        ).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["data"])
    except json.JSONDecodeError:
        data = {}
    return {
        "ts": row["ts"],
        "module": row["module"],
        "status": row["status"],
        "data": data,
        "error": row["error"],
        "stale": _is_stale(row["ts"]),
    }


def all_latest() -> dict[str, dict[str, Any] | None]:
    modules = (
        "health", "sessions", "tablespaces", "resources", "uptime",
        "invalid_objects", "long_queries", "connections", "host",
    )
    return {m: latest_snapshot(m) for m in modules}


def _is_stale(ts: str, max_age_seconds: int = 180) -> bool:
    try:
        parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - parsed).total_seconds() > max_age_seconds
    except ValueError:
        return True


def snapshot_history(module: str, metric: str | None = None, since: str | None = None,
                     limit: int = 2000) -> list[dict[str, Any]]:
    """Return stored samples for charts. `metric` selects monitor_samples;
    when omitted, returns snapshot timestamps for the module."""
    _ensure_schema()
    limit = max(1, min(limit, 10000))
    with _connect() as conn:
        if metric:
            rows = conn.execute(
                "SELECT ts, value, dims FROM monitor_samples "
                "WHERE metric = ? AND ts >= COALESCE(?, '0000') "
                "ORDER BY ts ASC LIMIT ?",
                (metric, since or "", limit),
            ).fetchall()
            return [
                {"ts": r["ts"], "value": r["value"],
                 "dims": json.loads(r["dims"] or "{}")}
                for r in rows
            ]
        rows = conn.execute(
            "SELECT ts, status, data FROM monitor_snapshots WHERE module = ? "
            "AND ts >= COALESCE(?, '0000') ORDER BY ts ASC LIMIT ?",
            (module, since or "", limit),
        ).fetchall()
        out = []
        for r in rows:
            try:
                data = json.loads(r["data"] or "{}")
            except json.JSONDecodeError:
                data = {}
            out.append({"ts": r["ts"], "status": r["status"], "data": data})
        return out


def record_samples_batch(rows: list[tuple[str, str, float | None, dict[str, Any]]]) -> None:
    if not rows:
        return
    _ensure_schema()
    with _LOCK, _connect() as conn:
        conn.executemany(
            "INSERT INTO monitor_samples (ts, metric, value, dims) VALUES (?, ?, ?, ?)",
            [(ts, m, v, json.dumps(d, default=str)) for ts, m, v, d in rows],
        )


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------
def upsert_alert(dedupe_key: str, rule: str, severity: str, title: str,
                 subject: str, measurement: dict[str, Any]) -> dict[str, Any]:
    """Create or refresh an alert. Returns the alert row dict."""
    _ensure_schema()
    ts = now()
    with _LOCK, _connect() as conn:
        row = conn.execute(
            "SELECT * FROM monitor_alerts WHERE dedupe_key = ?", (dedupe_key,)
        ).fetchone()
        if row is None:
            cur = conn.execute(
                "INSERT INTO monitor_alerts (dedupe_key, rule, severity, title, "
                "subject, state, measurement, first_seen, last_seen, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?)",
                (dedupe_key, rule, severity, title, subject,
                 json.dumps(measurement, default=str), ts, ts, ts),
            )
            alert_id = int(cur.lastrowid or 0)
            conn.execute(
                "INSERT INTO monitor_alert_events (alert_id, ts, event, detail) "
                "VALUES (?, ?, 'open', ?)",
                (alert_id, ts, json.dumps(measurement, default=str)[:4000]),
            )
        else:
            alert_id = int(row["id"])
            if row["state"] == "RESOLVED":
                # Condition recurred after recovery -> new incident on same key.
                conn.execute(
                    "UPDATE monitor_alerts SET state='OPEN', severity=?, title=?, "
                    "measurement=?, first_seen=?, last_seen=?, resolved_at=NULL, "
                    "acknowledged_at=NULL WHERE id=?",
                    (severity, title, json.dumps(measurement, default=str), ts, ts, alert_id),
                )
                conn.execute(
                    "INSERT INTO monitor_alert_events (alert_id, ts, event, detail) "
                    "VALUES (?, ?, 'reopened', ?)",
                    (alert_id, ts, json.dumps(measurement, default=str)[:4000]),
                )
            else:
                conn.execute(
                    "UPDATE monitor_alerts SET severity=?, title=?, measurement=?, "
                    "last_seen=? WHERE id=?",
                    (severity, title, json.dumps(measurement, default=str), ts, alert_id),
                )
    return get_alert(alert_id) or {}


def resolve_alert(dedupe_key: str, detail: dict[str, Any] | None = None) -> bool:
    _ensure_schema()
    ts = now()
    with _LOCK, _connect() as conn:
        row = conn.execute(
            "SELECT * FROM monitor_alerts WHERE dedupe_key = ?", (dedupe_key,)
        ).fetchone()
        if not row or row["state"] == "RESOLVED":
            return False
        conn.execute(
            "UPDATE monitor_alerts SET state='RESOLVED', resolved_at=? WHERE id=?",
            (ts, row["id"]),
        )
        conn.execute(
            "INSERT INTO monitor_alert_events (alert_id, ts, event, detail) "
            "VALUES (?, ?, 'resolved', ?)",
            (row["id"], ts, json.dumps(detail or {}, default=str)[:4000]),
        )
        return True


def acknowledge_alert(alert_id: int) -> dict[str, Any] | None:
    _ensure_schema()
    ts = now()
    with _LOCK, _connect() as conn:
        row = conn.execute(
            "SELECT * FROM monitor_alerts WHERE id = ?", (alert_id,)
        ).fetchone()
        if not row:
            return None
        if row["state"] == "OPEN":
            conn.execute(
                "UPDATE monitor_alerts SET state='ACKNOWLEDGED', acknowledged_at=? "
                "WHERE id=?",
                (ts, alert_id),
            )
            conn.execute(
                "INSERT INTO monitor_alert_events (alert_id, ts, event, detail) "
                "VALUES (?, ?, 'acknowledged', ?)",
                (alert_id, ts, "{}"),
            )
    return get_alert(alert_id)


def _alert_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        measurement = json.loads(row["measurement"] or "{}")
    except json.JSONDecodeError:
        measurement = {}
    duration_seconds = None
    try:
        end = row["resolved_at"] or now()
        start = datetime.fromisoformat(row["first_seen"].replace("Z", "+00:00"))
        fin = datetime.fromisoformat(end.replace("Z", "+00:00"))
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if fin.tzinfo is None:
            fin = fin.replace(tzinfo=timezone.utc)
        duration_seconds = max(0, int((fin - start).total_seconds()))
    except (ValueError, TypeError):
        pass
    return {
        "id": row["id"],
        "dedupe_key": row["dedupe_key"],
        "rule": row["rule"],
        "severity": row["severity"],
        "title": row["title"],
        "subject": row["subject"],
        "state": row["state"],
        "measurement": measurement,
        "first_seen": row["first_seen"],
        "last_seen": row["last_seen"],
        "resolved_at": row["resolved_at"],
        "acknowledged_at": row["acknowledged_at"],
        "duration_seconds": duration_seconds,
        "created_at": row["created_at"],
    }


def list_alerts(state: str | None = None, severity: str | None = None,
                limit: int = 200) -> list[dict[str, Any]]:
    _ensure_schema()
    limit = max(1, min(limit, 1000))
    clauses, params = [], []
    if state:
        clauses.append("state = ?")
        params.append(state.upper())
    if severity:
        clauses.append("severity = ?")
        params.append(severity.upper())
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM monitor_alerts {where} "
            "ORDER BY CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'WARNING' THEN 1 "
            "WHEN 'UNKNOWN' THEN 2 ELSE 3 END, last_seen DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
    return [_alert_dict(r) for r in rows]


def get_alert(alert_id: int) -> dict[str, Any] | None:
    _ensure_schema()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM monitor_alerts WHERE id = ?", (alert_id,)
        ).fetchone()
    if not row:
        return None
    return _alert_with_events(conn, row)


def get_alert_by_key(dedupe_key: str) -> dict[str, Any] | None:
    _ensure_schema()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM monitor_alerts WHERE dedupe_key = ?", (dedupe_key,)
        ).fetchone()
    if not row:
        return None
    return _alert_with_events(conn, row)


def _alert_with_events(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    events = conn.execute(
        "SELECT ts, event, detail FROM monitor_alert_events "
        "WHERE alert_id = ? ORDER BY ts ASC",
        (row["id"],),
    ).fetchall()
    out = _alert_dict(row)
    out["events"] = [
        {"ts": e["ts"], "event": e["event"],
         "detail": json.loads(e["detail"] or "{}") if e["detail"] else {}}
        for e in events
    ]
    return out


def open_alert_dedupe_keys() -> set[str]:
    _ensure_schema()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT dedupe_key FROM monitor_alerts WHERE state != 'RESOLVED'"
        ).fetchall()
    return {r["dedupe_key"] for r in rows}


# ---------------------------------------------------------------------------
# Connection events
# ---------------------------------------------------------------------------
def record_connection_event(ok: bool, classification: str = "",
                            latency_ms: int | None = None, detail: str = "") -> None:
    _ensure_schema()
    with _LOCK, _connect() as conn:
        conn.execute(
            "INSERT INTO monitor_connection_events (ts, ok, classification, "
            "latency_ms, detail) VALUES (?, ?, ?, ?, ?)",
            (now(), 1 if ok else 0, classification[:200], latency_ms,
             detail[:500]),
        )


def connection_events(limit: int = 200) -> list[dict[str, Any]]:
    _ensure_schema()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM monitor_connection_events ORDER BY id DESC LIMIT ?",
            (max(1, min(limit, 1000)),),
        ).fetchall()
    return [dict(r) for r in rows]


def connection_stats(window_hours: float = 24) -> dict[str, Any]:
    """Success/failure counters over a trailing window."""
    _ensure_schema()
    since = (datetime.now(timezone.utc) - timedelta(hours=window_hours)).isoformat(timespec="seconds")
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS total, SUM(ok) AS ok_count, "
            "SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS fail_count "
            "FROM monitor_connection_events WHERE ts >= ?",
            (since,),
        ).fetchone()
        last_ok = conn.execute(
            "SELECT ts, latency_ms FROM monitor_connection_events "
            "WHERE ok = 1 ORDER BY id DESC LIMIT 1"
        ).fetchone()
        last_fail = conn.execute(
            "SELECT ts, classification FROM monitor_connection_events "
            "WHERE ok = 0 ORDER BY id DESC LIMIT 1"
        ).fetchone()
        fails = conn.execute(
            "SELECT COUNT(*) AS c FROM monitor_connection_events "
            "WHERE ok = 0 ORDER BY id DESC LIMIT 50"
        ).fetchone()
        # consecutive failures from the newest event backwards
        consec = 0
        for r in conn.execute(
            "SELECT ok FROM monitor_connection_events ORDER BY id DESC LIMIT 50"
        ):
            if r["ok"]:
                break
            consec += 1
    total = int(row["total"] or 0)
    ok_count = int(row["ok_count"] or 0)
    return {
        "window_hours": window_hours,
        "total_checks": total,
        "successful": ok_count,
        "failed": int(row["fail_count"] or 0),
        "last_success_at": last_ok["ts"] if last_ok else None,
        "last_success_latency_ms": last_ok["latency_ms"] if last_ok else None,
        "last_failure_at": last_fail["ts"] if last_fail else None,
        "last_failure_classification": last_fail["classification"] if last_fail else None,
        "recent_failure_count": int(fails["c"] or 0),
        "consecutive_failures": consec,
    }


# ---------------------------------------------------------------------------
# Collector state + retention
# ---------------------------------------------------------------------------
def get_state(key: str, default: str = "") -> str:
    _ensure_schema()
    with _connect() as conn:
        row = conn.execute(
            "SELECT value FROM monitor_state WHERE key = ?", (key,)
        ).fetchone()
    return row["value"] if row else default


def set_state(key: str, value: str) -> None:
    _ensure_schema()
    with _LOCK, _connect() as conn:
        conn.execute(
            "INSERT INTO monitor_state (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def set_json(key: str, obj: Any) -> None:
    set_state(key, json.dumps(obj, default=str))


def get_json(key: str, default: Any = None) -> Any:
    raw = get_state(key)
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def prune(retention_days: int) -> dict[str, int]:
    """Delete monitoring rows older than the retention window."""
    _ensure_schema()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat(timespec="seconds")
    removed = {"snapshots": 0, "samples": 0, "connection_events": 0}
    with _LOCK, _connect() as conn:
        for table, key in (("monitor_snapshots", "snapshots"),
                           ("monitor_samples", "samples"),
                           ("monitor_connection_events", "connection_events")):
            cur = conn.execute(f"DELETE FROM {table} WHERE ts < ?", (cutoff,))
            removed[key] = cur.rowcount or 0
        # Alert events older than retention are kept while their alert lives;
        # resolved alerts older than retention are dropped entirely.
        conn.execute(
            "DELETE FROM monitor_alert_events WHERE alert_id IN ("
            "  SELECT id FROM monitor_alerts WHERE state='RESOLVED' "
            "  AND resolved_at < ?)",
            (cutoff,),
        )
        conn.execute(
            "DELETE FROM monitor_alerts WHERE state='RESOLVED' AND resolved_at < ?",
            (cutoff,),
        )
    return removed
