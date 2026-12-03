from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException

from app import db, store
from app.config import settings


router = APIRouter()

PUBLIC_KEYS = (
    "ORACLE_BIND_HOST",
    "ORACLE_PORT",
    "ORACLE_SERVICE",
    "ORACLE_HOST",
    "ORACLE_CHARACTERSET",
    "DEMO_SCHEMA",
)
SECRET_KEYS = ("ORACLE_PWD", "DEMO_SCHEMA_PASSWORD")


@router.get("/settings")
def get_settings() -> dict:
    return {
        "app": {"name": settings.app_name, "version": settings.version},
        "connection": {
            "host": settings.oracle_host,
            "port": settings.oracle_port,
            "service": settings.oracle_service,
            "schema": settings.schema,
            "password_configured": bool(settings.password),
        },
        "environment": [
            {"key": key, "value": os.environ.get(key, "not set"), "secret": False}
            for key in PUBLIC_KEYS
        ]
        + [
            {"key": key, "value": "set" if os.environ.get(key) else "not set", "secret": True}
            for key in SECRET_KEYS
        ],
        "paths": {
            "project_root": str(settings.project_root),
            "backups": str(settings.backups_dir),
            "container": settings.container_name,
            "volume": settings.volume_name,
        },
        "safety": [
            "The console binds to 127.0.0.1 only.",
            "Secrets are read from .env at runtime and never rendered.",
            "SQL Workbench is limited to read-only SELECT statements.",
            "Restore defaults to the separate ORACLEDOCK_DEMO_RESTORE schema.",
            "Legacy containers are inspected read-only and never modified.",
            "No command can delete the named data volume.",
        ],
    }


@router.post("/settings/test-connection")
def test_connection() -> dict:
    try:
        return db.ping()
    except Exception as exc:
        store.add_audit("settings.test_connection", "failed", str(exc)[:300])
        raise HTTPException(status_code=503, detail=str(exc)[:500])
