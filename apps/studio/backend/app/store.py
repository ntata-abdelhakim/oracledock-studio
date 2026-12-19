from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from app.config import settings


DB_PATH = settings.data_dir / "studio.db"
AUDIT_KEY_PATH = settings.data_dir / "audit_signing_key.pem"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

AUDIT_LIMIT = 500

_LOCK = threading.Lock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _audit_hash(ts: str, action: str, status: str, detail: str, prev_hash: str) -> str:
    payload = json.dumps(
        {"ts": ts, "action": action, "status": status, "detail": detail, "prev": prev_hash},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _audit_policy(key_id: str, signed_from: int) -> bytes:
    return f"{signed_from}:{key_id}".encode("utf-8")


def _fingerprint(public_key: Ed25519PublicKey) -> str:
    raw = public_key.public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return hashlib.sha256(raw).hexdigest()[:16]


def _public_pem(public_key: Ed25519PublicKey) -> str:
    return public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode("ascii")


def _load_signing_key() -> Ed25519PrivateKey | None:
    try:
        data = AUDIT_KEY_PATH.read_bytes()
    except OSError:
        return None
    try:
        key = serialization.load_pem_private_key(data, password=None)
    except (TypeError, ValueError):
        return None
    return key if isinstance(key, Ed25519PrivateKey) else None


def _write_signing_key(key: Ed25519PrivateKey) -> None:
    AUDIT_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    AUDIT_KEY_PATH.write_bytes(pem)
    try:
        os.chmod(AUDIT_KEY_PATH, 0o600)
    except OSError:
        pass


def _ensure_audit_key(conn: sqlite3.Connection) -> None:
    meta = conn.execute("SELECT key_id FROM audit_key WHERE id = 1").fetchone()
    key = _load_signing_key()
    if key is None:
        if meta is not None:
            return
        key = Ed25519PrivateKey.generate()
        _write_signing_key(key)
    public_key = key.public_key()
    if meta is None:
        conn.execute(
            "INSERT INTO audit_key (id, key_id, public_pem, signed_from, policy_sig, "
            "created_at) VALUES (1, ?, ?, NULL, NULL, ?)",
            (_fingerprint(public_key), _public_pem(public_key), now()),
        )


def _signing_context(
    conn: sqlite3.Connection,
) -> tuple[Ed25519PrivateKey | None, sqlite3.Row | None, str | None]:
    meta = conn.execute(
        "SELECT key_id, public_pem, signed_from, policy_sig, created_at "
        "FROM audit_key WHERE id = 1"
    ).fetchone()
    if meta is None:
        return None, None, "audit signing key is not initialised"
    key = _load_signing_key()
    if key is None:
        return None, meta, "signing key file is unavailable"
    if _fingerprint(key.public_key()) != meta["key_id"]:
        return None, meta, "signing key does not match the stored public key"
    return key, meta, None


def _prune_audit(conn: sqlite3.Connection) -> None:
    """Drop the oldest audit rows without breaking the hash chain."""
    total = conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
    if total <= AUDIT_LIMIT:
        return
    boundary = conn.execute(
        "SELECT id FROM audit_events ORDER BY id DESC LIMIT 1 OFFSET ?",
        (AUDIT_LIMIT - 1,),
    ).fetchone()
    if boundary is None:
        return
    boundary_id = int(boundary[0])
    head = conn.execute(
        "SELECT id, ts, hash FROM audit_events "
        "WHERE hash IS NOT NULL AND id < ? ORDER BY id DESC LIMIT 1",
        (boundary_id,),
    ).fetchone()
    if head is not None:
        conn.execute(
            "INSERT OR REPLACE INTO audit_anchor (id, seq, ts, hash, updated_at) "
            "VALUES (1, ?, ?, ?, ?)",
            (int(head["id"]), head["ts"], head["hash"], now()),
        )
    conn.execute("DELETE FROM audit_events WHERE id < ?", (boundary_id,))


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
                detail TEXT NOT NULL DEFAULT '',
                prev_hash TEXT,
                hash TEXT,
                sig TEXT,
                key_id TEXT
            );
            CREATE TABLE IF NOT EXISTS audit_anchor (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                seq INTEGER NOT NULL,
                ts TEXT NOT NULL,
                hash TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_key (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                key_id TEXT NOT NULL,
                public_pem TEXT NOT NULL,
                signed_from INTEGER,
                policy_sig TEXT,
                created_at TEXT NOT NULL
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
            CREATE TABLE IF NOT EXISTS backup_schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL DEFAULT 'interval',
                interval_hours INTEGER NOT NULL DEFAULT 24,
                run_at TEXT,
                days_of_week TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 0,
                retention_keep INTEGER NOT NULL DEFAULT 5,
                history_keep INTEGER,
                auto_prune INTEGER NOT NULL DEFAULT 0,
                catch_up TEXT NOT NULL DEFAULT 'run',
                next_run_at TEXT,
                last_run_at TEXT,
                last_finished_at TEXT,
                last_status TEXT,
                last_job_id TEXT,
                last_summary TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS scheduler_lock (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                owner TEXT NOT NULL DEFAULT '',
                expires_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                ip TEXT NOT NULL DEFAULT '',
                user_agent TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_auth_sessions_expires
                ON auth_sessions (expires_at);
            """
        )
        job_columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
        if "result" not in job_columns:
            conn.execute("ALTER TABLE jobs ADD COLUMN result TEXT")
        schedule_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(backup_schedules)")
        }
        if "history_keep" not in schedule_columns:
            conn.execute(
                "ALTER TABLE backup_schedules ADD COLUMN history_keep INTEGER"
            )
        audit_columns = {row[1] for row in conn.execute("PRAGMA table_info(audit_events)")}
        if "prev_hash" not in audit_columns:
            conn.execute("ALTER TABLE audit_events ADD COLUMN prev_hash TEXT")
        if "hash" not in audit_columns:
            conn.execute("ALTER TABLE audit_events ADD COLUMN hash TEXT")
        if "sig" not in audit_columns:
            conn.execute("ALTER TABLE audit_events ADD COLUMN sig TEXT")
        if "key_id" not in audit_columns:
            conn.execute("ALTER TABLE audit_events ADD COLUMN key_id TEXT")
        _ensure_audit_key(conn)
        legacy = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='backup_schedule'"
        ).fetchone()
        if legacy:
            row = conn.execute("SELECT * FROM backup_schedule WHERE id = 1").fetchone()
            if row is not None:
                conn.execute(
                    "INSERT OR IGNORE INTO backup_schedules "
                    "(name, kind, interval_hours, enabled, retention_keep, auto_prune, "
                    " next_run_at, last_run_at, last_finished_at, last_status, "
                    " last_job_id, last_summary, created_at, updated_at) "
                    "VALUES ('default', 'interval', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        row["interval_hours"],
                        row["enabled"],
                        row["retention_keep"],
                        row["auto_prune"],
                        row["next_run_at"],
                        row["last_run_at"],
                        row["last_finished_at"],
                        row["last_status"],
                        row["last_job_id"],
                        row["last_summary"],
                        row["updated_at"],
                        now(),
                    ),
                )
            conn.execute("DROP TABLE backup_schedule")
        conn.execute(
            "INSERT OR IGNORE INTO scheduler_lock (id, owner, expires_at, updated_at) "
            "VALUES (1, '', '', ?)",
            (now(),),
        )
        conn.execute(
            "UPDATE jobs SET status='interrupted', finished_at=?, error='server restarted' "
            "WHERE status IN ('queued','running')",
            (now(),),
        )
        _prune_audit(conn)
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


SCHEDULE_FIELDS = {
    "name",
    "kind",
    "interval_hours",
    "run_at",
    "days_of_week",
    "enabled",
    "retention_keep",
    "history_keep",
    "auto_prune",
    "catch_up",
    "next_run_at",
    "last_run_at",
    "last_finished_at",
    "last_status",
    "last_job_id",
    "last_summary",
}

_BOOL_FIELDS = {"enabled", "auto_prune"}
_INT_FIELDS = {"interval_hours", "retention_keep"}
_NULLABLE_INT_FIELDS = {"history_keep"}


def _schedule_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["enabled"] = bool(data["enabled"])
    data["auto_prune"] = bool(data["auto_prune"])
    raw_days = data.get("days_of_week") or ""
    data["days_of_week"] = (
        [int(part) for part in raw_days.split(",") if part.strip().isdigit()]
        if raw_days
        else []
    )
    return data


def list_backup_schedules() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM backup_schedules ORDER BY id"
        ).fetchall()
    return [_schedule_row(row) for row in rows]


def get_backup_schedule(schedule_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM backup_schedules WHERE id = ?", (schedule_id,)
        ).fetchone()
    return _schedule_row(row) if row else None


def _normalise_schedule_fields(fields: dict[str, Any]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for key, value in fields.items():
        if key in _BOOL_FIELDS:
            values[key] = int(bool(value))
        elif key in _INT_FIELDS:
            values[key] = int(value)
        elif key in _NULLABLE_INT_FIELDS:
            values[key] = int(value) if value is not None else None
        elif key == "days_of_week":
            values[key] = ",".join(str(int(day)) for day in sorted(set(value)))
        else:
            values[key] = value
    return values


def create_backup_schedule(fields: dict[str, Any]) -> dict[str, Any]:
    values = _normalise_schedule_fields(fields)
    values.setdefault("name", "schedule")
    values.setdefault("kind", "interval")
    values.setdefault("interval_hours", 24)
    values.setdefault("retention_keep", 5)
    values.setdefault("catch_up", "run")
    values.setdefault("days_of_week", "")
    values["enabled"] = int(bool(values.get("enabled", False)))
    values["auto_prune"] = int(bool(values.get("auto_prune", False)))
    values["created_at"] = now()
    values["updated_at"] = now()
    columns = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    with _LOCK, _connect() as conn:
        cursor = conn.execute(
            f"INSERT INTO backup_schedules ({columns}) VALUES ({marks})",
            list(values.values()),
        )
        schedule_id = cursor.lastrowid
    schedule = get_backup_schedule(schedule_id)
    if schedule is None:
        raise RuntimeError("Schedule insert failed")
    return schedule


def update_backup_schedule(schedule_id: int, **fields: Any) -> dict[str, Any] | None:
    unknown = set(fields) - SCHEDULE_FIELDS
    if unknown:
        raise ValueError(f"Unknown schedule field(s): {', '.join(sorted(unknown))}")
    if not fields:
        return get_backup_schedule(schedule_id)
    values = _normalise_schedule_fields(fields)
    values["updated_at"] = now()
    columns = ", ".join(f"{key} = ?" for key in values)
    with _LOCK, _connect() as conn:
        cursor = conn.execute(
            f"UPDATE backup_schedules SET {columns} WHERE id = ?",
            list(values.values()) + [schedule_id],
        )
        if cursor.rowcount == 0:
            return None
    return get_backup_schedule(schedule_id)


def finished_jobs_count() -> int:
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM jobs "
            "WHERE status NOT IN ('queued', 'running')"
        ).fetchone()
    return int(row["n"])


def prune_jobs(keep_finished: int) -> dict[str, Any]:
    """Delete finished jobs beyond the newest `keep_finished`.

    Queued and running jobs are never touched, so pruning cannot strand an
    in-flight backup, restore or operation.
    """
    with _LOCK, _connect() as conn:
        rows = conn.execute(
            "SELECT id FROM jobs WHERE status NOT IN ('queued', 'running') "
            "ORDER BY created_at DESC, rowid DESC"
        ).fetchall()
        doomed = [row["id"] for row in rows[keep_finished:]]
        for job_id in doomed:
            conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    return {"deleted": len(doomed), "deleted_ids": doomed}


def delete_backup_schedule(schedule_id: int) -> bool:
    with _LOCK, _connect() as conn:
        cursor = conn.execute(
            "DELETE FROM backup_schedules WHERE id = ?", (schedule_id,)
        )
        return cursor.rowcount > 0


def acquire_scheduler_lock(owner: str, ttl_seconds: int = 90) -> bool:
    """Cross-process scheduler lock backed by a single SQLite row.

    The UPDATE is serialised by BEGIN IMMEDIATE, so two console processes
    cannot both hold the lock. An expired lock is claimable by anyone.
    """
    stamp = now()
    expires = (
        datetime.now(timezone.utc).timestamp() + ttl_seconds
    )
    expires_at = datetime.fromtimestamp(expires, timezone.utc).isoformat(
        timespec="seconds"
    )
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            "UPDATE scheduler_lock SET owner = ?, expires_at = ?, updated_at = ? "
            "WHERE id = 1 AND expires_at < ?",
            (owner, expires_at, stamp, stamp),
        )
        if cursor.rowcount:
            return True
        row = conn.execute(
            "SELECT owner FROM scheduler_lock WHERE id = 1"
        ).fetchone()
        if row is not None and row["owner"] == owner:
            conn.execute(
                "UPDATE scheduler_lock SET expires_at = ?, updated_at = ? WHERE id = 1",
                (expires_at, stamp),
            )
            return True
        return False


def release_scheduler_lock(owner: str) -> None:
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE scheduler_lock SET owner = '', expires_at = '', updated_at = ? "
            "WHERE id = 1 AND owner = ?",
            (now(), owner),
        )


def add_audit(action: str, status: str, detail: str = "") -> None:
    ts = now()
    detail = detail[:2000]
    with _LOCK, _connect() as conn:
        row = conn.execute(
            "SELECT hash FROM audit_events WHERE hash IS NOT NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        prev_hash = row["hash"] if row is not None else ""
        digest = _audit_hash(ts, action, status, detail, prev_hash)
        key, meta, _ = _signing_context(conn)
        sig = None
        key_id = None
        if key is not None and meta is not None:
            sig = base64.b64encode(key.sign(bytes.fromhex(digest))).decode("ascii")
            key_id = meta["key_id"]
        cursor = conn.execute(
            "INSERT INTO audit_events "
            "(ts, action, status, detail, prev_hash, hash, sig, key_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, action, status, detail, prev_hash, digest, sig, key_id),
        )
        if sig is not None and meta is not None and meta["signed_from"] is None:
            signed_from = int(cursor.lastrowid)
            policy_sig = base64.b64encode(
                key.sign(_audit_policy(meta["key_id"], signed_from))
            ).decode("ascii")
            conn.execute(
                "UPDATE audit_key SET signed_from = ?, policy_sig = ? WHERE id = 1",
                (signed_from, policy_sig),
            )


def list_audit(
    limit: int = 30,
    offset: int = 0,
    action: str | None = None,
    status: str | None = None,
    since: str | None = None,
) -> list[dict[str, Any]]:
    where: list[str] = []
    args: list[Any] = []
    if action:
        where.append("action = ?")
        args.append(action)
    if status:
        where.append("status = ?")
        args.append(status)
    if since:
        where.append("ts >= ?")
        args.append(since)
    clause = f" WHERE {' AND '.join(where)}" if where else ""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM audit_events{clause} ORDER BY id DESC LIMIT ? OFFSET ?",
            args + [limit, offset],
        ).fetchall()
    return [dict(row) for row in rows]


def audit_page(
    limit: int = 30,
    offset: int = 0,
    action: str | None = None,
    status: str | None = None,
    since: str | None = None,
) -> dict[str, Any]:
    events = list_audit(
        limit=limit, offset=offset, action=action, status=status, since=since
    )
    where: list[str] = []
    args: list[Any] = []
    if action:
        where.append("action = ?")
        args.append(action)
    if status:
        where.append("status = ?")
        args.append(status)
    if since:
        where.append("ts >= ?")
        args.append(since)
    clause = f" WHERE {' AND '.join(where)}" if where else ""
    with _connect() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM audit_events{clause}", args
        ).fetchone()[0]
        actions = [
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT action FROM audit_events ORDER BY action"
            ).fetchall()
        ]
        statuses = [
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT status FROM audit_events ORDER BY status"
            ).fetchall()
        ]
    return {
        "events": events,
        "total": total,
        "limit": limit,
        "offset": offset,
        "filters": {"action": action, "status": status, "since": since},
        "actions": actions,
        "statuses": statuses,
    }


def audit_key_info() -> dict[str, Any] | None:
    """Return the public audit key and signing status. Never exposes the private key."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT key_id, public_pem, signed_from, created_at FROM audit_key WHERE id = 1"
        ).fetchone()
        if row is None:
            return None
        _, meta, error = _signing_context(conn)
    return {
        "key_id": row["key_id"],
        "fingerprint": row["key_id"],
        "algorithm": "Ed25519",
        "public_pem": row["public_pem"],
        "signed_from": row["signed_from"],
        "created_at": row["created_at"],
        "signing_available": error is None,
        "signing_error": error,
        "meta_present": meta is not None,
    }


def audit_export() -> dict[str, Any]:
    """Bundle the retained chain, public key and verification result for offline proof."""
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM audit_events ORDER BY id ASC").fetchall()
        key_row = conn.execute(
            "SELECT key_id, public_pem, signed_from, policy_sig, created_at "
            "FROM audit_key WHERE id = 1"
        ).fetchone()
        anchor_row = conn.execute(
            "SELECT seq, ts, hash FROM audit_anchor WHERE id = 1"
        ).fetchone()

    key = (
        {
            "key_id": key_row["key_id"],
            "fingerprint": key_row["key_id"],
            "algorithm": "Ed25519",
            "public_pem": key_row["public_pem"],
            "signed_from": key_row["signed_from"],
            "policy_sig": key_row["policy_sig"],
            "created_at": key_row["created_at"],
        }
        if key_row is not None
        else None
    )
    anchor = (
        {"seq": int(anchor_row["seq"]), "ts": anchor_row["ts"], "hash": anchor_row["hash"]}
        if anchor_row is not None
        else None
    )
    return {
        "format": "oracledock-audit-bundle",
        "version": 1,
        "generated_at": now(),
        "app": settings.app_name,
        "key": key,
        "anchor": anchor,
        "verification": verify_audit(),
        "events": [dict(row) for row in rows],
    }


def verify_audit() -> dict[str, Any]:
    """Recompute the hash chain and verify Ed25519 signatures from the oldest event."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, ts, action, status, detail, prev_hash, hash, sig, key_id "
            "FROM audit_events ORDER BY id ASC"
        ).fetchall()
        anchor_row = conn.execute(
            "SELECT seq, ts, hash FROM audit_anchor WHERE id = 1"
        ).fetchone()
        meta = conn.execute(
            "SELECT key_id, public_pem, signed_from, policy_sig "
            "FROM audit_key WHERE id = 1"
        ).fetchone()
        _, _, signing_error = _signing_context(conn)

    anchor = (
        {"seq": int(anchor_row["seq"]), "ts": anchor_row["ts"], "hash": anchor_row["hash"]}
        if anchor_row is not None
        else None
    )
    expected = anchor["hash"] if anchor else ""
    checked = 0
    legacy = 0
    signed = 0
    unsigned = 0
    unsigned_after = 0
    chain_head = anchor["hash"] if anchor else None
    chain_valid = True
    broken_at: int | None = None
    reason: str | None = None
    signature_broken_at: int | None = None
    signature_reason: str | None = None
    policy_error: str | None = None

    public_key: Ed25519PublicKey | None = None
    if meta is not None:
        try:
            loaded = serialization.load_pem_public_key(meta["public_pem"].encode("ascii"))
            if isinstance(loaded, Ed25519PublicKey):
                public_key = loaded
            else:
                policy_error = "stored audit public key is not Ed25519"
        except (TypeError, ValueError):
            policy_error = "stored audit public key is unreadable"
    else:
        policy_error = "audit signing key is not initialised"

    signed_from = (
        int(meta["signed_from"])
        if meta is not None and meta["signed_from"] is not None
        else None
    )
    has_signed_rows = any(
        row["sig"] is not None or row["key_id"] is not None for row in rows
    )
    if meta is not None and signed_from is not None:
        if public_key is None:
            policy_error = policy_error or "audit public key is unavailable"
        elif not meta["policy_sig"]:
            policy_error = "signing policy signature is missing"
        else:
            try:
                public_key.verify(
                    base64.b64decode(meta["policy_sig"]),
                    _audit_policy(meta["key_id"], signed_from),
                )
            except (InvalidSignature, TypeError, ValueError):
                policy_error = "signing policy signature is invalid"
    elif meta is not None and (meta["policy_sig"] or has_signed_rows):
        policy_error = "signing policy is incomplete"

    for row in rows:
        if row["hash"] is None:
            legacy += 1
            continue
        checked += 1

        if chain_valid:
            if row["prev_hash"] != expected:
                chain_valid = False
                broken_at = int(row["id"])
                reason = "prev_hash does not match the previous event"
            else:
                digest = _audit_hash(
                    row["ts"], row["action"], row["status"], row["detail"], row["prev_hash"]
                )
                if digest != row["hash"]:
                    chain_valid = False
                    broken_at = int(row["id"])
                    reason = "event content does not match its stored hash"
                else:
                    expected = row["hash"]
                    chain_head = row["hash"]

        if row["sig"] is not None:
            if public_key is None:
                if signature_broken_at is None:
                    signature_broken_at = int(row["id"])
                    signature_reason = "no public key is available to verify the signature"
            elif meta is None or row["key_id"] != meta["key_id"]:
                if signature_broken_at is None:
                    signature_broken_at = int(row["id"])
                    signature_reason = "signature key id does not match the stored key"
            else:
                try:
                    public_key.verify(
                        base64.b64decode(row["sig"]), bytes.fromhex(row["hash"])
                    )
                except (InvalidSignature, TypeError, ValueError):
                    if signature_broken_at is None:
                        signature_broken_at = int(row["id"])
                        signature_reason = "event signature does not match its hash"
                else:
                    signed += 1
        elif row["key_id"] is not None:
            if signature_broken_at is None:
                signature_broken_at = int(row["id"])
                signature_reason = "signed event lost its signature"
        else:
            unsigned += 1
            if signed_from is not None and int(row["id"]) >= signed_from:
                unsigned_after += 1
                if signing_error is None and signature_broken_at is None:
                    signature_broken_at = int(row["id"])
                    signature_reason = "signed event lost its signature"

    signatures_valid = (
        meta is not None
        and public_key is not None
        and policy_error is None
        and signature_broken_at is None
        and unsigned_after == 0
    )
    if signature_reason is None:
        if policy_error is not None:
            signature_reason = policy_error
        elif unsigned_after:
            signature_reason = (
                f"{unsigned_after} event(s) after the first signed event are unsigned"
            )

    return {
        "valid": chain_valid and policy_error is None and signature_broken_at is None,
        "chain_valid": chain_valid,
        "checked": checked,
        "legacy": legacy,
        "signed": signed,
        "unsigned": unsigned,
        "unsigned_after_signed_from": unsigned_after,
        "signed_from": signed_from,
        "signatures_valid": signatures_valid,
        "signing_available": signing_error is None,
        "signing_error": signing_error,
        "signature_broken_at": signature_broken_at,
        "signature_reason": signature_reason,
        "policy_error": policy_error,
        "key_id": meta["key_id"] if meta is not None else None,
        "key_fingerprint": meta["key_id"] if meta is not None else None,
        "anchored": anchor is not None,
        "anchor": anchor,
        "chain_head": chain_head,
        "broken_at": broken_at,
        "reason": reason,
        "generated_at": now(),
        "note": (
            "The hash chain makes edits, deletions and reordering of stored events "
            "evident. Ed25519 signatures bind each new event to the console's local "
            "audit key. This is not a remote attestation: an operator with both the "
            "database and the private key could rebuild the chain. Truncating the "
            "newest events is only detectable by comparing chain_head with an "
            "external copy."
        ),
    }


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

# ---------------------------------------------------------------------------
# Console authentication sessions
# ---------------------------------------------------------------------------
def create_auth_session(
    token_hash: str,
    username: str,
    expires_at: str,
    ip: str = "",
    user_agent: str = "",
) -> None:
    ts = now()
    with _LOCK, _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO auth_sessions "
            "(token_hash, username, created_at, expires_at, last_seen_at, ip, user_agent) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (token_hash, username, ts, expires_at, ts, ip[:200], user_agent[:400]),
        )


def get_auth_session(token_hash: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM auth_sessions WHERE token_hash = ?", (token_hash,)
        ).fetchone()
    return dict(row) if row is not None else None


def touch_auth_session(token_hash: str) -> None:
    with _LOCK, _connect() as conn:
        conn.execute(
            "UPDATE auth_sessions SET last_seen_at = ? WHERE token_hash = ?",
            (now(), token_hash),
        )


def delete_auth_session(token_hash: str) -> None:
    with _LOCK, _connect() as conn:
        conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (token_hash,))


def purge_expired_auth_sessions(before: str | None = None) -> int:
    cutoff = before or now()
    with _LOCK, _connect() as conn:
        cursor = conn.execute(
            "DELETE FROM auth_sessions WHERE expires_at <= ?", (cutoff,)
        )
        return int(cursor.rowcount or 0)


def count_auth_sessions() -> int:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()
    return int(row[0]) if row is not None else 0
