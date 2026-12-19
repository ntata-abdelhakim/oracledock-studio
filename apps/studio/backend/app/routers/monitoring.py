"""Database Observability Center API.

All endpoints are read-only except alert acknowledgement and monitoring
settings. They serve stored snapshots/history — they never trigger Oracle
monitoring queries on demand, so page refreshes stay cheap and cannot hammer
the database.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app import store
from app.config import settings
from app.monitoring import collector, diagnostics, history, oracle

router = APIRouter()

SEVERITY_ORDER = {"CRITICAL": 0, "WARNING": 1, "UNKNOWN": 2, "INFO": 3}


def _snap(module: str) -> dict[str, Any]:
    snap = history.latest_snapshot(module)
    return snap or {"ts": None, "status": "unavailable", "data": {},
                    "error": "no collection yet", "stale": True}


def _snap_response(module: str, **extra: Any) -> dict[str, Any]:
    snap = _snap(module)
    return {
        "collected_at": snap.get("ts"),
        "status": snap.get("status"),
        "stale": snap.get("stale", True),
        "error": snap.get("error"),
        "data": snap.get("data") or {},
        "freshness": _freshness(snap),
        **extra,
    }


def _freshness(snap: dict[str, Any]) -> dict[str, Any]:
    return {
        "collected_at": snap.get("ts"),
        "status": snap.get("status"),
        "stale": snap.get("stale", True),
        "error": snap.get("error"),
    }


def _with_diagnostics(alert: dict[str, Any]) -> dict[str, Any]:
    diag = diagnostics.for_rule(alert.get("rule", ""))
    return {**alert, "diagnostics": diag}


# ---------------------------------------------------------------------------
# Overview / health
# ---------------------------------------------------------------------------
@router.get("/monitoring/overview")
def monitoring_overview() -> dict[str, Any]:
    snaps = history.all_latest()
    health = snaps.get("health") or {}
    sessions = (snaps.get("sessions") or {}).get("data") or {}
    tablespaces = (snaps.get("tablespaces") or {}).get("data") or {}
    resources = (snaps.get("resources") or {}).get("data") or {}
    alerts = history.list_alerts(limit=500)
    open_alerts = [a for a in alerts if a["state"] != "RESOLVED"]

    ts_warnings = [
        t for t in tablespaces.get("permanent", [])
        if (t.get("risk_pct") if t.get("risk_pct") is not None
            else (t.get("usage_pct") or 0)) >= float(
            history.get_settings().get("ts_warn_pct", 75))
    ]
    host = resources.get("host") or {}
    oracle_res = resources.get("oracle") or {}

    worst = "UNKNOWN"
    if not (health and health.get("status") == "ok"):
        worst = "UNAVAILABLE"
    elif any(a["severity"] == "CRITICAL" for a in open_alerts):
        worst = "CRITICAL"
    elif open_alerts or ts_warnings:
        worst = "WARNING"
    elif health.get("status") == "ok":
        worst = "HEALTHY"

    return {
        "status": worst,
        "health": {
            **_freshness(health),
            "data": health.get("data") or {},
        },
        "sessions": {
            "active": sessions.get("active"),
            "total": sessions.get("total"),
            "user_sessions": sessions.get("user_sessions"),
            "blocked": sessions.get("blocked"),
            "long_running": sessions.get("long_running"),
            "collected_at": (snaps.get("sessions") or {}).get("ts"),
            "status": (snaps.get("sessions") or {}).get("status"),
            "stale": (snaps.get("sessions") or {}).get("stale", True),
        },
        "tablespaces": {
            "warning_count": len(ts_warnings),
            "max_usage_pct": max(
                (
                    t.get("risk_pct") if t.get("risk_pct") is not None
                    else (t.get("usage_pct") or 0)
                    for t in tablespaces.get("permanent", [])
                ),
                default=None,
            ),
            "collected_at": (snaps.get("tablespaces") or {}).get("ts"),
            "status": (snaps.get("tablespaces") or {}).get("status"),
            "stale": (snaps.get("tablespaces") or {}).get("stale", True),
        },
        "resources": {
            "oracle_db_cpu_pct": oracle_res.get("db_cpu_pct"),
            "container_cpu_pct": host.get("cpu_percent"),
            "container_mem_pct": host.get("mem_percent"),
            "collected_at": (snaps.get("resources") or {}).get("ts"),
            "status": (snaps.get("resources") or {}).get("status"),
            "stale": (snaps.get("resources") or {}).get("stale", True),
        },
        "alerts": {
            "open": len(open_alerts),
            "critical": sum(1 for a in open_alerts if a["severity"] == "CRITICAL"),
            "warning": sum(1 for a in open_alerts if a["severity"] == "WARNING"),
        },
        "collection": collector.manager.status(),
    }


@router.get("/monitoring/health")
def monitoring_health() -> dict[str, Any]:
    snap = _snap("health")
    return {**_snap_response("health"), "instance": snap.get("data") or {}}


@router.get("/monitoring/uptime")
def monitoring_uptime() -> dict[str, Any]:
    oracle_uptime = _snap("uptime")
    host_snap = _snap("host")
    host_data = host_snap.get("data") or {}
    inst = (oracle_uptime.get("data") or {})
    return {
        "oracle": {
            "startup_time": inst.get("startup_time"),
            "instance_uptime_seconds": inst.get("instance_uptime_seconds"),
            "freshness": _freshness(oracle_uptime),
        },
        "container": {
            "uptime_seconds": host_data.get("container_uptime_seconds"),
            "started_at": host_data.get("started_at"),
            "restart_count": host_data.get("restart_count"),
            "freshness": _freshness(host_snap),
        },
    }


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
@router.get("/monitoring/sessions")
def monitoring_sessions(
    status: str | None = Query(None),
    type_: str | None = Query(None, alias="type"),
    username: str | None = Query(None),
    blocked_only: bool = Query(False),
    long_only: bool = Query(False),
    q: str | None = Query(None),
    sort: str = Query("last_call_et"),
    order: str = Query("desc"),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    payload = history.get_json("latest_sessions") or {"ts": None, "rows": []}
    rows = list(payload.get("rows") or [])
    cfg = history.get_settings()
    long_warn = float(cfg.get("long_query_warn_seconds", 60))

    def match(r: dict[str, Any]) -> bool:
        if status and str(r.get("status") or "").upper() != status.upper():
            return False
        if type_ and str(r.get("type") or "").upper() != type_.upper():
            return False
        if username and str(r.get("username") or "").lower() != username.lower():
            return False
        if blocked_only and not r.get("blocking_session"):
            return False
        if long_only and (r.get("last_call_et") or 0) < long_warn \
                and str(r.get("status") or "").upper() != "ACTIVE":
            return False
        if q:
            needle = q.lower()
            hay = " ".join(str(r.get(k) or "") for k in
                           ("username", "machine", "program", "sql_id", "event"))
            if needle not in hay.lower():
                return False
        return True

    rows = [r for r in rows if match(r)]
    reverse = order.lower() != "asc"
    key = sort if sort in {"sid", "username", "status", "last_call_et",
                           "machine", "program", "event", "logon_time"} else "last_call_et"
    rows.sort(key=lambda r: (r.get(key) is None, r.get(key)), reverse=reverse)
    total = len(rows)
    page = rows[offset:offset + limit]
    counts_snap = history.latest_snapshot("sessions") or {}
    return {
        "collected_at": payload.get("ts"),
        "stale": _is_stale(payload.get("ts")),
        "counts": (counts_snap.get("data") or {}),
        "rows": page,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def _is_stale(ts: str | None, max_age: int = 180) -> bool:
    if not ts:
        return True
    from datetime import datetime, timezone
    try:
        parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - parsed).total_seconds() > max_age
    except ValueError:
        return True


@router.get("/monitoring/sessions/{sid}")
def monitoring_session_detail(
    sid: int,
    serial: int | None = Query(None),
) -> dict[str, Any]:
    payload = history.get_json("latest_sessions") or {"rows": []}
    for r in payload.get("rows") or []:
        if int(r.get("sid") or -1) == sid and (
            serial is None or int(r.get("serial") or -1) == serial
        ):
            return {"collected_at": payload.get("ts"), "stale": _is_stale(payload.get("ts")),
                    "session": r}
    raise HTTPException(status_code=404, detail="Session not in latest snapshot")


# ---------------------------------------------------------------------------
# Tablespaces / resources / objects / queries
# ---------------------------------------------------------------------------
@router.get("/monitoring/tablespaces")
def monitoring_tablespaces() -> dict[str, Any]:
    snap = _snap("tablespaces")
    data = dict(snap.get("data") or {})
    cfg = history.get_settings()
    for group in ("permanent", "temporary"):
        for t in data.get(group, []):
            pct = t.get("risk_pct")
            if pct is None:
                pct = t.get("usage_pct")
            if pct is None:
                t["status_level"] = "UNKNOWN"
            elif pct >= float(cfg["ts_crit_pct"]):
                t["status_level"] = "CRITICAL"
            elif pct >= float(cfg["ts_warn_pct"]):
                t["status_level"] = "WARNING"
            else:
                t["status_level"] = "OK"
    return {
        **_snap_response("tablespaces"),
        "permanent": data.get("permanent", []),
        "temporary": data.get("temporary", []),
        "thresholds": {"warn_pct": cfg["ts_warn_pct"], "crit_pct": cfg["ts_crit_pct"]},
    }


@router.get("/monitoring/resources")
def monitoring_resources() -> dict[str, Any]:
    snap = _snap("resources")
    data = snap.get("data") or {}
    return {
        **_snap_response("resources"),
        "oracle": data.get("oracle") or {},
        "host": data.get("host") or {},
    }


@router.get("/monitoring/invalid-objects")
def monitoring_invalid_objects(
    owner: str | None = Query(None),
    object_type: str | None = Query(None),
    q: str | None = Query(None),
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    payload = history.get_json("latest_invalid_objects") or {"ts": None, "rows": []}
    rows = list(payload.get("rows") or [])
    if owner:
        rows = [r for r in rows if str(r.get("owner") or "").upper() == owner.upper()]
    if object_type:
        rows = [r for r in rows if str(r.get("object_type") or "").upper() == object_type.upper()]
    if q:
        needle = q.lower()
        rows = [r for r in rows
                if needle in str(r.get("object_name") or "").lower()]
    total = len(rows)
    return {
        "collected_at": payload.get("ts"),
        "stale": _is_stale(payload.get("ts"), max_age=600),
        "rows": rows[offset:offset + limit],
        "total": total,
        "limit": limit,
        "offset": offset,
        "explanation": (
            "Invalid objects may fail at runtime or indicate broken "
            "dependencies after schema changes. Review before recompiling; "
            "the observability center never modifies objects."
        ),
    }


@router.get("/monitoring/long-queries")
def monitoring_long_queries(
    min_seconds: float | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    payload = history.get_json("latest_long_queries") or {"ts": None, "rows": []}
    rows = list(payload.get("rows") or [])
    if min_seconds is not None:
        rows = [r for r in rows if (r.get("last_call_et") or 0) >= min_seconds]
    cfg = history.get_settings()
    crit = float(cfg.get("long_query_crit_seconds", 300))
    for r in rows:
        et = r.get("last_call_et") or 0
        r["severity"] = "CRITICAL" if et >= crit else "WARNING"
    return {
        "collected_at": payload.get("ts"),
        "stale": _is_stale(payload.get("ts")),
        "warn_seconds": payload.get("warn_seconds"),
        "crit_seconds": crit,
        "rows": rows[offset:offset + limit],
        "total": len(rows),
        "limit": limit,
        "offset": offset,
        "note": "SQL text is truncated to 500 chars and contains no bind "
                "values. Read-only: the center never executes or modifies "
                "monitored statements.",
    }


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------
@router.get("/monitoring/connections")
def monitoring_connections(
    limit: int = Query(200, ge=1, le=1000),
) -> dict[str, Any]:
    stats = history.connection_stats(24)
    events = history.connection_events(limit)
    configured = oracle.configured()
    return {
        "configured": configured,
        "monitor_user": settings.monitor_schema if configured else None,
        "stats_24h": stats,
        "events": events,
        "classifications": {
            "oracle_unavailable": "listener/network unreachable or instance down",
            "authentication_failure": "monitoring credentials rejected (ORA-01017)",
            "insufficient_privileges": "missing SELECT grant on a required view",
            "network_failure": "TCP/connectivity failure to the listener",
            "query_failure": "monitoring query error (see module errors)",
        },
    }


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------
@router.get("/monitoring/alerts")
def monitoring_alerts(
    state: str | None = Query(None),
    severity: str | None = Query(None),
    rule: str | None = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    alerts = history.list_alerts(state=state, severity=severity, limit=1000)
    if rule:
        alerts = [a for a in alerts if a["rule"] == rule]
    alerts.sort(key=lambda a: (
        SEVERITY_ORDER.get(a["severity"], 9),
        0 if a["state"] == "OPEN" else 1 if a["state"] == "ACKNOWLEDGED" else 2,
    ))
    total = len(alerts)
    page = alerts[offset:offset + limit]
    return {
        "alerts": [_with_diagnostics(a) for a in page],
        "total": total,
        "limit": limit,
        "offset": offset,
        "open_total": sum(1 for a in history.list_alerts(limit=1000)
                          if a["state"] != "RESOLVED"),
    }


@router.get("/monitoring/alerts/{alert_id}")
def monitoring_alert_detail(alert_id: int) -> dict[str, Any]:
    alert = history.get_alert(alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    return _with_diagnostics(alert)


class AckBody(BaseModel):
    note: str | None = None


@router.post("/monitoring/alerts/{alert_id}/acknowledge")
def monitoring_alert_acknowledge(alert_id: int, body: AckBody | None = None) -> dict[str, Any]:
    alert = history.get_alert(alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    if alert["state"] == "RESOLVED":
        raise HTTPException(status_code=409, detail="Alert already resolved")
    updated = history.acknowledge_alert(alert_id)
    store.add_audit(
        "monitor.alert", "acknowledged",
        f"{alert['severity']} {alert['title']}",
    )
    return _with_diagnostics(updated or alert)


# ---------------------------------------------------------------------------
# History / collection status / settings
# ---------------------------------------------------------------------------
@router.get("/monitoring/history")
def monitoring_history(
    module: str = Query(...),
    metric: str | None = Query(None),
    since: str | None = Query(None),
    limit: int = Query(1000, ge=1, le=10000),
) -> dict[str, Any]:
    if module not in {"health", "sessions", "tablespaces", "resources", "uptime",
                      "invalid_objects", "long_queries", "connections", "host"}:
        raise HTTPException(status_code=400, detail="Unknown monitoring module")
    rows = history.snapshot_history(module, metric=metric, since=since, limit=limit)
    return {"module": module, "metric": metric, "points": rows, "count": len(rows)}


@router.get("/monitoring/collection-status")
def monitoring_collection_status() -> dict[str, Any]:
    status = collector.manager.status()
    snaps = history.all_latest()
    modules = {}
    for name, snap in snaps.items():
        modules[name] = {
            "status": (snap or {}).get("status", "unavailable"),
            "collected_at": (snap or {}).get("ts"),
            "stale": (snap or {}).get("stale", True),
            "error": (snap or {}).get("error"),
        }
    conn = history.connection_stats(24)
    return {
        "collector": status,
        "modules": modules,
        "connection": conn,
        "monitor_configured": oracle.configured(),
        "monitor_user": settings.monitor_schema if oracle.configured() else None,
    }


class SettingsPatch(BaseModel):
    intervals: dict[str, int] | None = None
    thresholds: dict[str, float] | None = None
    retention_days: int | None = None


@router.get("/monitoring/settings")
def monitoring_get_settings() -> dict[str, Any]:
    cfg = history.get_settings()
    return {
        "values": cfg,
        "interval_keys": list(history.INTERVAL_KEYS),
        "threshold_keys": list(history.THRESHOLD_KEYS),
        "defaults": history.DEFAULT_SETTINGS,
        "monitor_enabled": settings.monitor_enabled,
        "monitor_configured": oracle.configured(),
    }


@router.patch("/monitoring/settings")
def monitoring_patch_settings(body: SettingsPatch) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    if body.intervals:
        patch.update(body.intervals)
    if body.thresholds:
        patch.update(body.thresholds)
    if body.retention_days is not None:
        patch["retention_days"] = body.retention_days
    if not patch:
        raise HTTPException(status_code=400, detail="No settings provided")
    updated = history.update_settings(patch)
    store.add_audit(
        "monitor.settings", "updated",
        ",".join(sorted(patch.keys())),
    )
    return {"values": updated}
