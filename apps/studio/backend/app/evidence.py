from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app import backups, service, store
from app.config import settings


RESTORE_PATTERN = re.compile(
    r"RESTORE_OK target=(\S+) src_rows=(\d+) dst_rows=(\d+) src_tables=(\d+) dst_tables=(\d+)"
)
RESTORE_DICT_PATTERN = re.compile(
    r"\[restore\] \{['\"]target['\"]: ['\"]([^'\"]+)['\"], "
    r"['\"]src_rows['\"]: ['\"](\d+)['\"], "
    r"['\"]dst_rows['\"]: ['\"](\d+)['\"], "
    r"['\"]src_tables['\"]: ['\"](\d+)['\"], "
    r"['\"]dst_tables['\"]: ['\"](\d+)['\"]"
)
PERSISTENCE_PATTERN = re.compile(
    r"test_marker_survives_force_recreate.{0,240}?\.\.\. ok", re.DOTALL
)


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    return raw.decode("utf-8", errors="replace")


def _latest_full_test_text() -> tuple[str, str | None]:
    for job in store.list_jobs(limit=50):
        if job["kind"] == "tests_full" and job["status"] == "succeeded" and job.get("output"):
            return job["output"], f"job {job['id']}"
    evidence = settings.project_root / "docs" / "evidence" / "tests.txt"
    if evidence.exists():
        return _read_text(evidence), "docs/evidence/tests.txt"
    return "", None


def _secrets_ok() -> tuple[bool, str]:
    env_file = settings.project_root / ".env"
    example = settings.project_root / ".env.example"
    gitignore = settings.project_root / ".gitignore"
    ignore_text = gitignore.read_text(encoding="utf-8", errors="replace") if gitignore.exists() else ""
    compose = (settings.project_root / "compose.yaml").read_text(encoding="utf-8", errors="replace")
    ignored = any(line.strip() in {".env", "*.env"} for line in ignore_text.splitlines())
    runtime_refs = "${ORACLE_PWD" in compose and "${DEMO_SCHEMA_PASSWORD" in compose
    ok = env_file.exists() and example.exists() and ignored and runtime_refs
    detail = (
        ".env present and git-ignored; compose injects passwords from the environment"
        if ok
        else "Review .env handling; secrets must stay runtime-only"
    )
    return ok, detail


def _reproducible_ok() -> tuple[bool, str]:
    compose = (settings.project_root / "compose.yaml").read_text(encoding="utf-8", errors="replace")
    digest = re.search(r"@sha256:[0-9a-f]{64}", compose) is not None
    example = (settings.project_root / ".env.example").exists()
    modules = len(list((settings.project_root / "database" / "init" / "sql").glob("0*.sql")))
    ok = digest and example and modules >= 5
    return ok, f"digest pinned={digest}, .env.example={example}, init modules={modules}"


def acceptance() -> dict[str, Any]:
    status = service.status()
    dump_list = backups.list_dumps()
    test_text, test_source = _latest_full_test_text()

    container_ok = (
        status["container"].get("status") == "running"
        and status["container"].get("health") == "healthy"
    )
    db_ok = bool(status["database"].get("connected"))
    persistence_ok = bool(PERSISTENCE_PATTERN.search(test_text))
    restore_match = RESTORE_PATTERN.search(test_text)
    restore_dict = None if restore_match else RESTORE_DICT_PATTERN.search(test_text)
    restore_values = None
    if restore_match:
        restore_values = (
            restore_match.group(1),
            int(restore_match.group(2)),
            int(restore_match.group(3)),
            int(restore_match.group(4)),
            int(restore_match.group(5)),
        )
    elif restore_dict:
        restore_values = (
            restore_dict.group(1),
            int(restore_dict.group(2)),
            int(restore_dict.group(3)),
            int(restore_dict.group(4)),
            int(restore_dict.group(5)),
        )
    restore_ok = bool(
        restore_values
        and restore_values[1] == restore_values[2]
        and restore_values[4] >= 5
    )
    backup_ok = len(dump_list) > 0
    secrets_ok, secrets_detail = _secrets_ok()
    repro_ok, repro_detail = _reproducible_ok()

    items = [
        {
            "id": "startup",
            "label": "Database starts correctly",
            "status": "pass" if container_ok else "fail",
            "detail": (
                f"container {status['container'].get('status')} / "
                f"{status['container'].get('health')}"
            ),
        },
        {
            "id": "connections",
            "label": "Application connections work",
            "status": "pass" if db_ok else "fail",
            "detail": (
                f"{settings.schema}@{status['endpoint']['host']}:{status['endpoint']['port']}"
                f"/{status['endpoint']['service']}"
                if db_ok
                else (status["database"].get("error") or "connection failed")
            ),
        },
        {
            "id": "persistence",
            "label": "Data persists after container recreation",
            "status": "pass" if persistence_ok else "pending",
            "detail": (
                f"marker survived --force-recreate ({test_source})"
                if persistence_ok
                else "run the full gate from Test Center to prove persistence"
            ),
        },
        {
            "id": "backup_restore",
            "label": "Backup and restore verified",
            "status": "pass" if backup_ok and restore_ok else "pending",
            "detail": (
                f"{len(dump_list)} dump(s); verified restore into "
                f"{restore_values[0]} with "
                f"{restore_values[1]}/{restore_values[2]} rows, "
                f"{restore_values[3]}/{restore_values[4]} tables"
                if restore_values
                else f"{len(dump_list)} dump(s); no verified restore evidence yet"
            ),
        },
        {
            "id": "secrets",
            "label": "Secrets are not embedded in the image or repository",
            "status": "pass" if secrets_ok else "fail",
            "detail": secrets_detail,
        },
        {
            "id": "reproducible",
            "label": "Configuration is reproducible",
            "status": "pass" if repro_ok else "fail",
            "detail": repro_detail,
        },
    ]
    passed = sum(1 for item in items if item["status"] == "pass")
    return {
        "items": items,
        "summary": {"passed": passed, "total": len(items)},
        "test_source": test_source,
        "dumps": len(dump_list),
    }
