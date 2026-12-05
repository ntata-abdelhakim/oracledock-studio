from __future__ import annotations

import hashlib
import hmac
import json
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import settings

# Data Pump reports imported table data as:
#   . . imported "ORACLEDOCK_DEMO_RESTORE"."EMPLOYEES"   9.8 KB   12 rows
_IMPORT_RE = re.compile(
    r'\. \. imported "(?P<schema>[^"]+)"\."(?P<table>[^"]+)"\s+'
    r"(?P<size>[0-9.]+ [KMG]B)\s+(?P<rows>[0-9]+) rows"
)

# Cache verified digests by (path, size, mtime, expected checksum). Re-hashing
# a large dump on every API poll would be wasteful; a changed dump or sidecar
# produces a different key and is verified again.
_CHECKSUM_CACHE: dict[str, tuple[int, int, str, str | None]] = {}
_CHECKSUM_LOCK = threading.Lock()


def ensure_dir() -> Path:
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    return settings.backups_dir


def disk_guard() -> dict[str, Any]:
    """Free-space guard for backup creation on the backups volume.

    Fails open when the filesystem cannot be measured: an unreadable stat
    must not silently disable backups, and the retention path only deletes.
    """
    min_gb = float(getattr(settings, "backup_min_free_gb", 0) or 0)
    directory = settings.backups_dir
    probe = directory if directory.exists() else directory.parent
    try:
        free_bytes = shutil.disk_usage(str(probe)).free
    except OSError:
        return {"ok": True, "free_gb": None, "min_free_gb": min_gb}
    free_gb = free_bytes / (1024**3)
    return {
        "ok": min_gb <= 0 or free_gb >= min_gb,
        "free_gb": round(free_gb, 2),
        "min_free_gb": min_gb,
    }


def ensure_backup_disk_space() -> dict[str, Any]:
    guard = disk_guard()
    if not guard["ok"]:
        raise ValueError(
            f"Insufficient disk space for backup: {guard['free_gb']} GB free, "
            f"minimum {guard['min_free_gb']:g} GB required"
        )
    return guard


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_sidecar(checksum_path: Path) -> str | None:
    try:
        parts = checksum_path.read_text(encoding="utf-8", errors="replace").split()
    except OSError:
        return None
    if not parts:
        return None
    value = parts[0].strip().lower()
    return value or None


def verify_checksum(path: Path, checksum: str | None) -> bool | None:
    """Return True/False when a recorded checksum can be checked, else None."""
    if not checksum:
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    key = str(path)
    with _CHECKSUM_LOCK:
        cached = _CHECKSUM_CACHE.get(key)
    if (
        cached
        and cached[0] == stat.st_size
        and cached[1] == stat.st_mtime_ns
        and cached[2] == checksum
    ):
        return None if cached[3] is None else cached[3] == "match"
    try:
        actual = sha256_file(path)
    except OSError:
        return None
    state = "match" if hmac.compare_digest(actual, checksum.lower()) else "mismatch"
    with _CHECKSUM_LOCK:
        _CHECKSUM_CACHE[key] = (stat.st_size, stat.st_mtime_ns, checksum, state)
    return state == "match"


def _checksum_state(checksum: str | None, verified: bool | None) -> str:
    if not checksum:
        return "missing"
    if verified is True:
        return "verified"
    if verified is False:
        return "mismatch"
    return "unreadable"


def inspect_dumps(create: bool = False) -> dict[str, Any]:
    """Inspect dumps and verify SHA-256 sidecars without mutating the archive.

    `create=False` keeps the health probe read-only: it never creates the
    backups directory or writes sidecar files.
    """
    directory: Path = settings.backups_dir
    if not directory.exists():
        if create:
            directory.mkdir(parents=True, exist_ok=True)
        else:
            return {"directory": str(directory), "exists": False, "dumps": []}
    items = []
    try:
        paths = sorted(
            directory.glob("*.dmp"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        paths = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            continue
        checksum = _read_sidecar(Path(str(path) + ".sha256"))
        verified = verify_checksum(path, checksum)
        items.append(
            {
                "name": path.name,
                "size_bytes": stat.st_size,
                "modified": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(timespec="seconds"),
                "checksum": checksum,
                "checksum_verified": verified,
                "checksum_state": _checksum_state(checksum, verified),
                "download_url": f"/api/backups/{path.name}/download",
            }
        )
    return {"directory": str(directory), "exists": True, "dumps": items}


def list_dumps() -> list[dict[str, Any]]:
    return inspect_dumps(create=True)["dumps"]


def dump_path(name: str) -> Path:
    candidate = Path(name)
    if candidate.name != name or candidate.suffix.lower() != ".dmp":
        raise ValueError("Invalid dump name")
    directory = ensure_dir()
    path = directory / name
    if not path.is_file():
        raise FileNotFoundError(name)
    return path


def _manifest_path(log_path: Path) -> Path:
    return log_path.with_suffix(".manifest.json")


def _load_manifest(log_path: Path) -> dict[str, Any] | None:
    path = _manifest_path(log_path)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    tables = payload.get("tables")
    if not isinstance(tables, list):
        payload["tables"] = []
    for key in ("missing_tables", "extra_tables", "row_mismatches"):
        if not isinstance(payload.get(key), list):
            payload[key] = []
    payload.setdefault("format", "oracledock-restore-manifest/1")
    return payload


def derive_manifest_from_log(text: str, log_name: str) -> dict[str, Any] | None:
    """Best-effort per-table proof for restores that predate manifest files.

    The evidence is exactly what Data Pump wrote in its import log, so it is
    labelled as derived rather than being presented as a full row comparison.
    """
    tables: list[dict[str, Any]] = []
    seen: set[str] = set()
    target: str | None = None
    for match in _IMPORT_RE.finditer(text):
        name = match.group("table")
        if name in seen:
            continue
        seen.add(name)
        target = target or match.group("schema")
        tables.append(
            {
                "name": name,
                "source_rows": None,
                "target_rows": int(match.group("rows")),
                "match": True,
            }
        )
    if not tables:
        return None
    ok = "successfully completed" in text and "ORA-" not in text
    return {
        "format": "oracledock-restore-manifest/derived",
        "derived_from": "datapump-log",
        "ok": ok,
        "source": None,
        "target": target,
        "dump": None,
        "replace": None,
        "verified_at": None,
        "source_tables": None,
        "target_tables": len(tables),
        "verified_tables": len(tables),
        "source_rows": None,
        "target_rows": sum(int(item["target_rows"]) for item in tables),
        "rows_matched": ok,
        "missing_tables": [],
        "extra_tables": [],
        "row_mismatches": [],
        "tables": tables,
        "log": log_name,
        "error": None if ok else "import log does not report success",
    }


def _manifest_summary(manifest: dict[str, Any]) -> str:
    if manifest.get("error"):
        return str(manifest["error"])[:300]
    verified = manifest.get("verified_tables")
    total = manifest.get("target_tables")
    rows = manifest.get("target_rows")
    parts = []
    if isinstance(verified, int) and isinstance(total, int):
        if manifest.get("derived_from"):
            parts.append(f"{total} tables imported")
        else:
            parts.append(f"{verified}/{total} tables verified")
    elif isinstance(total, int):
        parts.append(f"{total} tables imported")
    if isinstance(rows, int):
        parts.append(f"{rows} rows")
    if manifest.get("derived_from"):
        parts.append("derived from import log")
    return " · ".join(parts) or ("verified" if manifest.get("ok") else "verification failed")


def restore_logs(limit: int = 10) -> list[dict[str, Any]]:
    directory = ensure_dir()
    logs = []
    paths = sorted(
        directory.glob("restore_*.log"), key=lambda p: p.stat().st_mtime, reverse=True
    )[:limit]
    for path in paths:
        stat = path.stat()
        summary = ""
        ok = False
        text = ""
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
        manifest = _load_manifest(path)
        if manifest is None and text:
            manifest = derive_manifest_from_log(text, path.name)
        if manifest is not None:
            ok = bool(manifest.get("ok"))
            summary = _manifest_summary(manifest)
        else:
            for line in reversed(text.splitlines()):
                stripped = line.strip()
                if stripped:
                    summary = stripped[:300]
                    ok = "successfully completed" in stripped or "RESTORE_OK" in stripped
                    break
        logs.append(
            {
                "name": path.name,
                "size_bytes": stat.st_size,
                "modified": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(timespec="seconds"),
                "summary": summary,
                "ok": ok,
                "source": "restore",
                "manifest": manifest,
            }
        )
    return logs


def log_tail(name: str, lines: int = 200) -> dict[str, Any]:
    candidate = Path(name)
    if candidate.name != name or not name.startswith("restore_") or not name.endswith(".log"):
        raise ValueError("Invalid restore log name")
    path = ensure_dir() / name
    if not path.is_file():
        raise FileNotFoundError(name)
    text = path.read_text(encoding="utf-8", errors="replace")
    tail = text.splitlines()[-max(20, min(lines, 2000)):]
    return {"source": "restore", "name": name, "lines": tail, "error": None}


MIN_RETENTION = 1
MAX_RETENTION = 50


def normalise_keep(keep: int) -> int:
    try:
        value = int(keep)
    except (TypeError, ValueError):
        raise ValueError("Retention keep must be an integer")
    if value < MIN_RETENTION or value > MAX_RETENTION:
        raise ValueError(
            f"Retention keep must be between {MIN_RETENTION} and {MAX_RETENTION}"
        )
    return value


def retention_preview(keep: int) -> dict[str, Any]:
    """Show which verified dumps a retention pass would remove. Read-only.

    Dumps without a matching, verified SHA-256 sidecar are never candidates:
    retention only removes evidence the console has already proven intact.
    """
    keep = normalise_keep(keep)
    state = inspect_dumps(create=False)
    dumps = state["dumps"]
    verified = [item for item in dumps if item["checksum_state"] == "verified"]
    protected = [
        {
            "name": item["name"],
            "reason": item["checksum_state"],
            "size_bytes": item["size_bytes"],
        }
        for item in dumps
        if item["checksum_state"] != "verified"
    ]
    keep_items = verified[:keep]
    delete_items = verified[keep:]
    return {
        "keep": keep,
        "directory": state["directory"],
        "total_dumps": len(dumps),
        "verified": len(verified),
        "protected": protected,
        "keep_names": [item["name"] for item in keep_items],
        "delete": [
            {
                "name": item["name"],
                "size_bytes": item["size_bytes"],
                "modified": item["modified"],
                "checksum": item["checksum"],
            }
            for item in delete_items
        ],
        "delete_bytes": sum(item["size_bytes"] for item in delete_items),
        "safe": keep >= MIN_RETENTION,
    }


def _safe_backup_child(directory: Path, name: str) -> Path:
    candidate = Path(name)
    if candidate.name != name or candidate.suffix.lower() != ".dmp":
        raise ValueError("Invalid dump name")
    path = (directory / candidate).resolve()
    if path.parent != directory.resolve():
        raise ValueError("Dump path escapes the backups directory")
    return path


def retention_apply(keep: int) -> dict[str, Any]:
    """Delete verified dumps beyond the retention count. Never deletes the newest.

    The plan is recomputed immediately before deletion, so a dump that appears
    or changes between preview and apply is handled by the same rules. Only
    dump, sidecar and matching Data Pump log files inside the backups directory
    are removed.
    """
    preview = retention_preview(keep)
    directory = ensure_dir()
    deleted: list[str] = []
    errors: list[str] = []
    freed = 0
    for item in preview["delete"]:
        try:
            path = _safe_backup_child(directory, item["name"])
        except ValueError as exc:
            errors.append(f"{item['name']}: {exc}")
            continue
        if not path.is_file():
            errors.append(f"{item['name']}: file disappeared before deletion")
            continue
        # Re-check the sidecar immediately before unlinking.
        checksum = _read_sidecar(Path(str(path) + ".sha256"))
        if verify_checksum(path, checksum) is not True:
            errors.append(f"{item['name']}: checksum could not be re-verified")
            continue
        try:
            path.unlink()
        except OSError as exc:
            errors.append(f"{item['name']}: {exc}")
            continue
        deleted.append(item["name"])
        freed += item["size_bytes"]
        for companion in (Path(str(path) + ".sha256"), path.with_suffix(".log")):
            try:
                if companion.is_file() and companion.resolve().parent == directory.resolve():
                    companion.unlink()
            except OSError:
                pass
    return {
        **preview,
        "deleted": deleted,
        "deleted_count": len(deleted),
        "errors": errors,
        "freed_bytes": freed,
    }

