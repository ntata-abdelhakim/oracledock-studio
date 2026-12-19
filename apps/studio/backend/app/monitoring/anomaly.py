"""Rule-based anomaly detection for the observability center.

Deterministic rules only — no external AI. Each rule produces a *finding*:
{dedupe_key, rule, severity, title, subject, measurement}. The engine then
reconciles findings against persisted alerts: new findings open alerts,
recurring findings refresh ``last_seen`` (suppressed as duplicates), and
findings that disappear resolve their alerts.

A finding is never produced for a metric that could not be collected.
"""
from __future__ import annotations

from typing import Any

from app.monitoring import history


def _f(dedupe_key: str, rule: str, severity: str, title: str,
       subject: str = "", **measurement: Any) -> dict[str, Any]:
    return {
        "dedupe_key": dedupe_key,
        "rule": rule,
        "severity": severity,
        "title": title,
        "subject": subject,
        "measurement": measurement,
    }


def evaluate(snapshot: dict[str, dict[str, Any] | None],
             settings: dict[str, Any],
             extra: dict[str, Any]) -> list[dict[str, Any]]:
    """Produce the current set of anomaly findings.

    ``snapshot`` is history.all_latest()-style: module -> snapshot dict or
    None. ``extra`` carries collector-computed context (connection ok,
    container restart delta, oracle cpu delta, module errors).
    """
    findings: list[dict[str, Any]] = []

    def data(module: str) -> dict[str, Any]:
        snap = snapshot.get(module)
        return (snap or {}).get("data") or {}

    def ok(module: str) -> bool:
        snap = snapshot.get(module)
        return bool(snap and snap.get("status") == "ok")

    # --- Database unreachable -------------------------------------------------
    conn_ok = bool(extra.get("connection_ok"))
    if not conn_ok:
        findings.append(_f(
            "database_unreachable", "database_unreachable", "CRITICAL",
            "Oracle database unreachable",
            classification=extra.get("connection_classification", "unknown"),
            last_error=(extra.get("connection_error") or "")[:300],
        ))

    # --- Instance not OPEN ------------------------------------------------------
    if conn_ok and ok("health"):
        hd = data("health")
        open_mode = str(hd.get("open_mode") or "").upper()
        inst_status = str(hd.get("instance_status") or "").upper()
        if open_mode and open_mode not in {"READ WRITE", "READ ONLY"}:
            findings.append(_f(
                "instance_not_open", "instance_not_open", "CRITICAL",
                f"Database not OPEN (open_mode={open_mode})",
                open_mode=open_mode, instance_status=inst_status,
            ))
        elif inst_status and inst_status not in {"OPEN"}:
            findings.append(_f(
                "instance_not_open", "instance_not_open", "CRITICAL",
                f"Instance status {inst_status}",
                open_mode=open_mode, instance_status=inst_status,
            ))

    # --- Tablespaces ---------------------------------------------------------------
    if ok("tablespaces"):
        for ts in data("tablespaces").get("permanent", []):
            # Measure against the autoextend ceiling when known; fall back to
            # the allocation fill for older snapshots / fixtures.
            pct = ts.get("risk_pct")
            if pct is None:
                pct = ts.get("usage_pct")
            if pct is None:
                continue
            name = ts.get("tablespace_name", "?")
            if pct >= float(settings["ts_crit_pct"]):
                findings.append(_f(
                    f"tablespace:{name}", "tablespace_critical", "CRITICAL",
                    f"{name} tablespace utilization {pct:.0f}%",
                    subject=name, usage_pct=pct,
                    used_mb=ts.get("used_mb"), allocated_mb=ts.get("allocated_mb"),
                    threshold_pct=settings["ts_crit_pct"],
                ))
            elif pct >= float(settings["ts_warn_pct"]):
                findings.append(_f(
                    f"tablespace:{name}", "tablespace_warning", "WARNING",
                    f"{name} tablespace utilization {pct:.0f}%",
                    subject=name, usage_pct=pct,
                    used_mb=ts.get("used_mb"), allocated_mb=ts.get("allocated_mb"),
                    threshold_pct=settings["ts_warn_pct"],
                ))

    # --- Sessions ------------------------------------------------------------------
    if ok("sessions"):
        sd = data("sessions")
        active = sd.get("active") or 0
        warn_n = int(settings["session_warn_active"])
        if active >= warn_n:
            findings.append(_f(
                "excessive_sessions", "excessive_sessions", "WARNING",
                f"Active sessions {active} >= {warn_n}",
                active_sessions=active, total_sessions=sd.get("total"),
                threshold=warn_n,
            ))

    # --- Long-running queries ---------------------------------------------------------
    lq_rows = extra.get("long_query_rows")
    if lq_rows is None:
        lq_rows = data("long_queries").get("queries", []) if ok("long_queries") else []
    if ok("long_queries") and lq_rows:
        crit = int(settings["long_query_crit_seconds"])
        warn = int(settings["long_query_warn_seconds"])
        for q in lq_rows[:20]:
            et = q.get("last_call_et") or 0
            sid = q.get("sid")
            key = f"longquery:{sid}:{q.get('sql_id') or ''}"
            if et >= crit:
                findings.append(_f(
                    key, "long_running_query_critical", "CRITICAL",
                    f"Session {sid} running {int(et)}s",
                    subject=f"sid={sid}", sid=sid, sql_id=q.get("sql_id"),
                    elapsed_seconds=et, username=q.get("username"),
                    threshold_seconds=crit,
                ))
            elif et >= warn:
                findings.append(_f(
                    key, "long_running_query", "WARNING",
                    f"Session {sid} running {int(et)}s",
                    subject=f"sid={sid}", sid=sid, sql_id=q.get("sql_id"),
                    elapsed_seconds=et, username=q.get("username"),
                    threshold_seconds=warn,
                ))

    # --- Invalid objects --------------------------------------------------------------
    if ok("invalid_objects"):
        count = data("invalid_objects").get("count", 0)
        if count:
            findings.append(_f(
                "invalid_objects", "invalid_objects", "WARNING",
                f"{count} invalid database object(s)",
                invalid_count=count,
            ))

    # --- Connection failures ------------------------------------------------------------
    conn_stats = extra.get("connection_stats") or {}
    fail_threshold = int(settings["connection_fail_warn"])
    if (conn_stats.get("consecutive_failures") or 0) >= fail_threshold and conn_ok:
        # Only alert when the DB is reachable again — repeated failures while
        # down are already covered by database_unreachable.
        findings.append(_f(
            "repeated_connection_failures", "repeated_connection_failures",
            "WARNING",
            f"{conn_stats['consecutive_failures']} consecutive connection "
            f"failures before recovery",
            consecutive_failures=conn_stats["consecutive_failures"],
            last_failure_classification=conn_stats.get("last_failure_classification"),
        ))

    # --- Container memory -----------------------------------------------------------------
    host = data("resources").get("host") or extra.get("host_stats") or {}
    mem_pct = host.get("mem_percent")
    if mem_pct is not None and mem_pct >= float(settings["container_mem_crit_pct"]):
        findings.append(_f(
            "container_memory", "container_memory_critical", "CRITICAL",
            f"Container memory {mem_pct:.0f}% of limit",
            mem_percent=mem_pct,
            mem_usage=host.get("mem_usage"), mem_limit=host.get("mem_limit"),
            threshold_pct=settings["container_mem_crit_pct"],
        ))

    # --- Container restart -------------------------------------------------------------------
    restart_delta = extra.get("container_restart_delta")
    if restart_delta and restart_delta > 0:
        findings.append(_f(
            "container_restart", "container_restart", "WARNING",
            f"Container restarted {restart_delta} time(s)",
            restart_count_delta=restart_delta,
            restart_count=(extra.get("host_stats") or {}).get("restart_count"),
        ))

    # --- Collection unavailable --------------------------------------------------------------
    module_errors = extra.get("module_errors") or {}
    for module, err in module_errors.items():
        if err:
            findings.append(_f(
                f"collection:{module}", "collection_unavailable", "UNKNOWN",
                f"Monitoring module '{module}' unavailable",
                module=module, error=str(err)[:300],
            ))

    return findings


def reconcile(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Sync findings to persisted alerts.

    Returns {"opened": [dedupe_key...], "resolved": [dedupe_key...],
    "refreshed": int} so callers can audit meaningful transitions without
    scanning the alerts table.
    """
    prior_open = history.open_alert_dedupe_keys()
    seen_keys = {f["dedupe_key"] for f in findings}
    opened: list[str] = []
    refreshed = 0
    for f in findings:
        was_open = f["dedupe_key"] in prior_open
        history.upsert_alert(
            dedupe_key=f["dedupe_key"], rule=f["rule"], severity=f["severity"],
            title=f["title"], subject=f.get("subject", ""),
            measurement=f.get("measurement", {}),
        )
        if was_open:
            refreshed += 1
        else:
            opened.append(f["dedupe_key"])
    resolved_keys = prior_open - seen_keys
    resolved: list[str] = []
    for key in resolved_keys:
        if history.resolve_alert(key, {"reason": "condition cleared"}):
            resolved.append(key)
    return {"opened": opened, "resolved": resolved, "refreshed": refreshed}
