from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app import backups, docker_state, evidence, fingerprint, health, service, store


router = APIRouter()


@router.get("/status")
def get_status() -> dict:
    return service.status()


@router.get("/health")
def get_health(force: bool = Query(False)) -> dict:
    """Read-only component health. Never starts Docker or the database."""
    return health.snapshot(force=force)


@router.get("/fingerprint")
def get_fingerprint(force: bool = Query(False)) -> dict:
    """Read-only environment fingerprint with no secret values."""
    return fingerprint.snapshot(force=force)


@router.get("/audit")
def get_audit(
    limit: int = Query(30, ge=1, le=500),
    offset: int = Query(0, ge=0),
    action: str | None = Query(None),
    status: str | None = Query(None),
    since: str | None = Query(None),
) -> dict:
    """Paged audit trail with optional filters. Backward compatible event list."""
    return store.audit_page(
        limit=limit, offset=offset, action=action, status=status, since=since
    )


@router.get("/audit/verify")
def verify_audit() -> dict:
    """Recompute the tamper-evident audit hash chain and signatures. Read-only."""
    return store.verify_audit()


@router.get("/audit/key")
def get_audit_key() -> dict:
    """Return the public Ed25519 key used to sign new audit events."""
    key = store.audit_key_info()
    if key is None:
        raise HTTPException(status_code=404, detail="audit signing key is not initialised")
    return key


@router.get("/audit/export")
def export_audit() -> dict:
    """Download a bundle that can be verified offline with tools/verify_audit_bundle.py."""
    return store.audit_export()


@router.get("/acceptance")
def get_acceptance() -> dict:
    return evidence.acceptance()


@router.get("/logs")
def get_logs(
    source: str = Query("container"),
    tail: int = Query(200, ge=20, le=2000),
    name: str | None = Query(None),
) -> dict:
    try:
        if source == "restore":
            logs = backups.restore_logs(limit=1)
            if not name:
                if not logs:
                    return {"source": "restore", "lines": [], "error": "no restore logs yet"}
                name = logs[0]["name"]
            return backups.log_tail(name, tail)
        return docker_state.container_logs(tail)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Log file not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)[:500])
