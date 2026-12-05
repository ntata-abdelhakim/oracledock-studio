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

from app import store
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


def trash_dir() -> Path:
    directory = ensure_dir() / ".trash"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _trash_name(path: Path) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{path.name}"


def _move_to_trash(path: Path) -> Path | None:
    """Move a file into .trash with a timestamped unique name. Same volume,
    so this is a rename and needs no extra disk space."""
    target_dir = trash_dir()
    name = _trash_name(path)
    target = target_dir / name
    counter = 1
    while target.exists():
        target = target_dir / f"{name}.{counter}"
        counter += 1
    try:
        shutil.move(str(path), str(target))
    except OSError:
        return None
    return target


def _discard_file(path: Path) -> str:
    """Remove one file: to .trash when enabled, permanently otherwise.

    Returns 'trashed', 'deleted' or 'error'."""
    if getattr(settings, "backup_trash", True):
        if _move_to_trash(path) is not None:
            return "trashed"
        # Fall through to unlink only if the move genuinely failed and the
        # file still exists; never unlink a file we already moved.
        if not path.exists():
            return "trashed"
    try:
        path.unlink()
        return "deleted"
    except OSError:
        return "error"


def purge_trash() -> dict[str, Any]:
    """Permanently remove .trash entries older than the configured TTL."""
    days = max(1, int(getattr(settings, "backup_trash_days", 7) or 7))
    directory = trash_dir()
    cutoff = datetime.now(timezone.utc).timestamp() - days * 86400
    removed = 0
    freed = 0
    for entry in directory.iterdir():
        try:
            stat = entry.stat()
        except OSError:
            continue
        if stat.st_mtime > cutoff:
            continue
        try:
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink()
            removed += 1
            freed += stat.st_size
        except OSError:
            pass
    return {"removed": removed, "freed_bytes": freed, "days": days}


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
MAX_HISTORY_KEEP = 500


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


def normalise_history_keep(value: Any) -> int | None:
    """Optional second retention bound for restore logs and job history."""
    if value in (None, ""):
        return None
    try:
        keep = int(value)
    except (TypeError, ValueError):
        raise ValueError("History keep must be an integer or null")
    if keep < 1 or keep > MAX_HISTORY_KEEP:
        raise ValueError(
            f"History keep must be between 1 and {MAX_HISTORY_KEEP}"
        )
    return keep


def _restore_log_paths(directory: Path) -> list[Path]:
    try:
        return sorted(
            directory.glob("restore_*.log"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return []


def _iso_mtime(path: Path) -> str:
    try:
        return datetime.fromtimestamp(
            path.stat().st_mtime, tz=timezone.utc
        ).isoformat(timespec="seconds")
    except OSError:
        return ""


def _history_preview(history_keep: int | None) -> dict[str, Any] | None:
    if history_keep is None:
        return None
    directory = ensure_dir()
    logs = _restore_log_paths(directory)
    entries = []
    delete_bytes = 0
    for path in logs[history_keep:]:
        try:
            stat = path.stat()
        except OSError:
            continue
        manifest = _manifest_path(path)
        manifest_size = 0
        if manifest.is_file():
            try:
                manifest_size = manifest.stat().st_size
            except OSError:
                pass
        delete_bytes += stat.st_size + manifest_size
        entries.append(
            {
                "name": path.name,
                "size_bytes": stat.st_size + manifest_size,
                "modified": _iso_mtime(path),
                "manifest": manifest.name if manifest.is_file() else None,
            }
        )
    finished = store.finished_jobs_count()
    return {
        "restore_logs": {
            "total": len(logs),
            "keep": history_keep,
            "delete": entries,
            "delete_bytes": delete_bytes,
        },
        "jobs": {
            "finished": finished,
            "keep": history_keep,
            "delete_count": max(0, finished - history_keep),
        },
    }


def _history_apply(history_keep: int) -> dict[str, Any]:
    directory = ensure_dir()
    resolved_dir = directory.resolve()
    deleted_logs: list[str] = []
    errors: list[str] = []
    freed = 0
    for path in _restore_log_paths(directory)[history_keep:]:
        resolved = path.resolve()
        if (
            resolved.parent != resolved_dir
            or not path.name.startswith("restore_")
            or not path.name.endswith(".log")
        ):
            errors.append(f"{path.name}: refused unsafe restore log path")
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        manifest = _manifest_path(path)
        outcome = _discard_file(path)
        if outcome == "error":
            errors.append(f"{path.name}: could not remove restore log")
            continue
        deleted_logs.append(path.name)
        freed += stat.st_size
        if manifest.is_file():
            try:
                freed += manifest.stat().st_size
                _discard_file(manifest)
            except OSError:
                pass
    jobs_result = store.prune_jobs(history_keep)
    return {
        "restore_logs_deleted": deleted_logs,
        "restore_logs_deleted_count": len(deleted_logs),
        "jobs_deleted": jobs_result["deleted"],
        "freed_bytes": freed,
        "errors": errors,
    }


def replicate_dump(name: str) -> dict[str, Any] | None:
    """Copy a verified dump and its sidecar to the configured off-site dir.

    Returns None when ORACLEDOCK_BACKUP_COPY_DIR is unset. The source dump
    must still verify against its .sha256 sidecar before anything is copied,
    and the copy is re-hashed afterwards so a truncated transfer is reported
    rather than trusted. The copy target is outside the backups directory,
    so retention and .trash never touch it.
    """
    raw_target = str(getattr(settings, "backup_copy_dir", "") or "").strip()
    if not raw_target:
        return None
    directory = ensure_dir()
    try:
        dump_path = _safe_backup_child(directory, name)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not dump_path.is_file():
        return {"ok": False, "error": f"{name}: dump not found"}
    checksum = _read_sidecar(Path(str(dump_path) + ".sha256"))
    if verify_checksum(dump_path, checksum) is not True:
        return {"ok": False, "error": f"{name}: source checksum failed verification"}
    target_dir = Path(raw_target)
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "error": f"copy dir unavailable: {exc}"}
    copied: list[str] = []
    try:
        destination = target_dir / dump_path.name
        shutil.copy2(dump_path, destination)
        if verify_checksum(destination, checksum) is not True:
            destination.unlink(missing_ok=True)
            return {"ok": False, "error": f"{dump_path.name}: copy failed checksum verification"}
        copied.append(dump_path.name)
        sidecar = Path(str(dump_path) + ".sha256")
        if sidecar.is_file():
            sidecar_dest = target_dir / sidecar.name
            shutil.copy2(sidecar, sidecar_dest)
            if sidecar_dest.read_bytes() != sidecar.read_bytes():
                sidecar_dest.unlink(missing_ok=True)
                return {"ok": False, "error": f"{sidecar.name}: copy content mismatch"}
            copied.append(sidecar.name)
    except OSError as exc:
        return {"ok": False, "error": f"copy failed: {exc}"}
    return {"ok": True, "target": str(target_dir), "copied": copied}


def retention_preview(keep: int, history_keep: int | None = None) -> dict[str, Any]:
    """Show which verified dumps a retention pass would remove. Read-only.

    Dumps without a matching, verified SHA-256 sidecar are never candidates:
    retention only removes evidence the console has already proven intact.
    When `history_keep` is given, the plan also covers the newest-N bound for
    restore logs/manifests and finished job history.
    """
    keep = normalise_keep(keep)
    history_keep = normalise_history_keep(history_keep)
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
    result = {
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
    history = _history_preview(history_keep)
    if history is not None:
        result["history"] = history
    return result


def _safe_backup_child(directory: Path, name: str) -> Path:
    candidate = Path(name)
    if candidate.name != name or candidate.suffix.lower() != ".dmp":
        raise ValueError("Invalid dump name")
    path = (directory / candidate).resolve()
    if path.parent != directory.resolve():
        raise ValueError("Dump path escapes the backups directory")
    return path


def retention_apply(keep: int, history_keep: int | None = None) -> dict[str, Any]:
    """Remove verified dumps beyond the retention count. Never deletes the newest.

    Files move to a timestamped `.trash` folder (purged after
    `backup_trash_days`) unless `ORACLEDOCK_BACKUP_TRASH` disables it, in
    which case removal is permanent.

    The plan is recomputed immediately before deletion, so a dump that appears
    or changes between preview and apply is handled by the same rules. Only
    dump, sidecar and matching Data Pump log files inside the backups directory
    are removed. When `history_keep` is given, the same pass also prunes
    restore logs/manifests and finished job rows beyond that count; queued and
    running jobs are never touched.
    """
    preview = retention_preview(keep, history_keep)
    directory = ensure_dir()
    purge = purge_trash()
    deleted: list[str] = []
    errors: list[str] = []
    freed = 0
    trashed = 0
    for item in preview["delete"]:
        try:
            path = _safe_backup_child(directory, item["name"])
        except ValueError as exc:
            errors.append(f"{item['name']}: {exc}")
            continue
        if not path.is_file():
            errors.append(f"{item['name']}: file disappeared before deletion")
            continue
        # Re-check the sidecar immediately before removing.
        checksum = _read_sidecar(Path(str(path) + ".sha256"))
        if verify_checksum(path, checksum) is not True:
            errors.append(f"{item['name']}: checksum could not be re-verified")
            continue
        outcome = _discard_file(path)
        if outcome == "error":
            errors.append(f"{item['name']}: could not remove dump")
            continue
        trashed += outcome == "trashed"
        deleted.append(item["name"])
        freed += item["size_bytes"]
        for companion in (Path(str(path) + ".sha256"), path.with_suffix(".log")):
            try:
                if companion.is_file() and companion.resolve().parent == directory.resolve():
                    _discard_file(companion)
            except OSError:
                pass
    history_result = None
    if history_keep is not None:
        history_result = _history_apply(history_keep)
        errors.extend(
            f"history: {item}" for item in history_result["errors"]
        )
    result = {
        **preview,
        "deleted": deleted,
        "deleted_count": len(deleted),
        "trashed_count": trashed,
        "trash_dir": str(trash_dir()) if trashed or purge["removed"] else None,
        "trash_purged": purge,
        "errors": errors,
        "freed_bytes": freed,
    }
    if history_result is not None:
        result["history"] = history_result
        result["freed_bytes"] += history_result["freed_bytes"]
    return result

