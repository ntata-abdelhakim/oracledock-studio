"""Monitoring collector: a single daemon thread that samples Oracle and the
container on configurable intervals and persists results to SQLite.

Design rules (mirroring the job/scheduler architecture):
- One thread, sequential module collection — no overlapping runs.
- A failure in one module never blocks the others.
- Every Oracle statement comes from ``queries.py``; nothing user-supplied.
- Failed collections preserve the last good snapshot (marked stale by age)
  and record the sanitized error.
- High-volume row data (sessions, invalid objects, long queries) is kept in
  ``monitor_state`` as the latest payload only; history stores counts and
  small summaries, keeping studio.db bounded.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

from app import store
from app.config import settings
from app.monitoring import anomaly, history, host, oracle, queries

TICK_SECONDS = 10
_MODULE_TIMEOUT = 25  # seconds per module, enforced by oracledb call_timeout

# module -> (settings interval key, collector function name)
MODULES: dict[str, tuple[str, str]] = {
    "health": ("interval_health", "collect_health"),
    "sessions": ("interval_sessions", "collect_sessions"),
    "tablespaces": ("interval_tablespaces", "collect_tablespaces"),
    "resources": ("interval_resources", "collect_resources"),
    "host": ("interval_resources", "collect_host"),
    "invalid_objects": ("interval_invalid_objects", "collect_invalid_objects"),
    "long_queries": ("interval_long_queries", "collect_long_queries"),
}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _to_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _rows(result: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in r.items() if k != "_duration_ms"} for r in result]


class MonitoringCollector:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._last_run: dict[str, float] = {}
        self._last_prune = 0.0
        self._module_errors: dict[str, str] = {}
        self._last_db_cpu: tuple[float, float] | None = None  # (monotonic, seconds)
        self._last_success_at: str | None = None
        self._last_tick_at: str | None = None
        self._last_reconcile: dict[str, int] = {}
        self._collection_count = 0

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        if not settings.monitor_enabled:
            return
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._loop, name="studio-monitor", daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def status(self) -> dict[str, Any]:
        cfg = history.get_settings()
        with self._lock:
            return {
                "enabled": settings.monitor_enabled,
                "running": bool(self._thread and self._thread.is_alive()),
                "last_tick_at": self._last_tick_at,
                "last_success_at": self._last_success_at,
                "collection_count": self._collection_count,
                "module_errors": dict(self._module_errors),
                "intervals": {k: cfg[k] for k in history.INTERVAL_KEYS},
                "thresholds": {k: cfg[k] for k in history.THRESHOLD_KEYS},
            }

    def _loop(self) -> None:
        # Prime every module on first tick.
        while not self._stop.wait(2):
            try:
                self.tick()
            except Exception as exc:
                self._module_errors["collector"] = str(exc)[:300]

    # ------------------------------------------------------------------
    # Tick
    # ------------------------------------------------------------------
    def tick(self, now_monotonic: float | None = None) -> dict[str, Any]:
        """Run all due modules once, then reconcile alerts. Exposed for tests."""
        cfg = history.get_settings()
        now_mono = now_monotonic if now_monotonic is not None else time.monotonic()
        ran: list[str] = []
        for module, (interval_key, fn_name) in MODULES.items():
            interval = int(cfg.get(interval_key, 30))
            last = self._last_run.get(module, 0.0)
            if now_mono - last < interval:
                continue
            self._last_run[module] = now_mono
            try:
                getattr(self, fn_name)(cfg)
                ran.append(module)
                self._module_errors.pop(module, None)
            except Exception as exc:
                message = oracle.classify(exc) if isinstance(exc, Exception) else str(exc)[:300]
                self._module_errors[module] = message[:300]
                history.record_snapshot(module, "unavailable", {}, message[:500])
        self._last_tick_at = _utcnow()
        if ran:
            self._collection_count += 1
            self._last_success_at = _utcnow()
            self._reconcile(cfg)
        # Hourly retention prune.
        if now_mono - self._last_prune > 3600:
            self._last_prune = now_mono
            try:
                history.prune(int(cfg.get("retention_days", 7)))
            except Exception:
                pass
        return {"ran": ran, "errors": dict(self._module_errors)}

    # ------------------------------------------------------------------
    # Modules
    # ------------------------------------------------------------------
    def collect_health(self, cfg: dict[str, Any]) -> None:
        started = time.perf_counter()
        try:
            rows = oracle.query(queries.Q_HEALTH, timeout_ms=_MODULE_TIMEOUT * 1000)
        except Exception as exc:
            history.record_connection_event(
                False, classification=oracle.classify(exc)[:200],
                detail=str(exc)[:300],
            )
            raise
        latency_ms = int((time.perf_counter() - started) * 1000)
        history.record_connection_event(True, latency_ms=latency_ms)
        row = rows[0] if rows else {}
        data = {
            "instance_name": row.get("instance_name"),
            "host_name": row.get("host_name"),
            "instance_status": row.get("instance_status"),
            "database_status": row.get("database_status"),
            "startup_time": _iso(row.get("startup_time")),
            "version": row.get("version"),
            "db_name": row.get("db_name"),
            "open_mode": row.get("open_mode"),
            "database_role": row.get("database_role"),
            "log_mode": row.get("log_mode"),
            "collected_at": _utcnow(),
            "latency_ms": latency_ms,
        }
        history.record_snapshot("health", "ok", data)
        self._record_uptime(row)

    def collect_sessions(self, cfg: dict[str, Any]) -> None:
        warn = int(cfg.get("long_query_warn_seconds", 60))
        counts = oracle.query(
            queries.Q_SESSIONS_COUNTS, {"long_warn": warn},
            timeout_ms=_MODULE_TIMEOUT * 1000,
        )
        c = counts[0] if counts else {}
        rows = _rows(oracle.query(queries.Q_SESSIONS, timeout_ms=_MODULE_TIMEOUT * 1000))
        ts = _utcnow()
        for r in rows:
            r["last_call_et"] = _to_float(r.get("last_call_et"))
        history.set_json("latest_sessions", {"ts": ts, "rows": rows})
        data = {
            "total": int(c.get("total") or 0),
            "background": int(c.get("background") or 0),
            "user_sessions": int(c.get("user_sessions") or 0),
            "active": int(c.get("active") or 0),
            "inactive": int(c.get("inactive") or 0),
            "blocked": int(c.get("blocked") or 0),
            "long_running": int(c.get("long_running") or 0),
            "collected_at": ts,
        }
        history.record_snapshot("sessions", "ok", data)
        history.record_samples_batch([
            (ts, "total_sessions", data["total"], {}),
            (ts, "active_sessions", data["active"], {}),
            (ts, "blocked_sessions", data["blocked"], {}),
            (ts, "long_running_sessions", data["long_running"], {}),
        ])

    def collect_tablespaces(self, cfg: dict[str, Any]) -> None:
        perm = _rows(oracle.query(queries.Q_TABLESPACES, timeout_ms=_MODULE_TIMEOUT * 1000))
        temp = _rows(oracle.query(queries.Q_TEMP_TABLESPACES, timeout_ms=_MODULE_TIMEOUT * 1000))
        permanent = []
        for r in perm:
            allocated = _to_float(r.get("allocated_bytes")) or 0.0
            free = _to_float(r.get("free_bytes")) or 0.0
            used = max(allocated - free, 0.0)
            # A datafile's MAXBYTES is its autoextend ceiling; summing the
            # datafiles gives the largest size the tablespace can grow to.
            # Preallocated SYSTEM/SYSAUX datafiles routinely sit near 100% of
            # their *current* allocation while still having ample headroom, so
            # utilisation is measured against the ceiling when one exists.
            max_bytes = _to_float(r.get("max_bytes")) or 0.0
            ceiling = max(max_bytes, allocated)
            max_mb = round(max_bytes / 1048576, 1) if max_bytes else None
            allocated_mb = round(allocated / 1048576, 1)
            pct = round(100.0 * used / allocated, 1) if allocated else None
            risk_pct = round(100.0 * used / ceiling, 1) if ceiling else None
            permanent.append({
                "tablespace_name": r.get("tablespace_name"),
                "status": r.get("status"),
                "contents": "PERMANENT",
                "allocated_mb": allocated_mb,
                "used_mb": round(used / 1048576, 1),
                "free_mb": round(free / 1048576, 1),
                "usage_pct": pct,
                "risk_pct": risk_pct,
                "autoext_count": int(r.get("autoext_count") or 0),
                "max_mb": max_mb,
                "max_possible_mb": max_mb if max_mb and max_mb > allocated_mb else None,
            })
        temporary = []
        for r in temp:
            allocated = _to_float(r.get("allocated_mb"))
            free_mb = _to_float(r.get("free_mb"))
            used_mb = (allocated - free_mb) if (allocated is not None and free_mb is not None) else None
            pct = round(100.0 * used_mb / allocated, 1) if allocated and used_mb is not None else None
            temporary.append({
                "tablespace_name": r.get("tablespace_name"),
                "status": r.get("status"),
                "contents": "TEMPORARY",
                "allocated_mb": allocated,
                "used_mb": used_mb,
                "free_mb": free_mb,
                "usage_pct": pct,
                "risk_pct": pct,
                "autoext_count": None,
                "max_mb": None,
                "max_possible_mb": None,
            })
        ts = _utcnow()
        history.record_snapshot("tablespaces", "ok",
                                {"permanent": permanent, "temporary": temporary,
                                 "collected_at": ts})
        for item in permanent:
            # The trend and the alert rules track risk against the growth
            # ceiling, not the fill level of the current allocation.
            value = item.get("risk_pct")
            if value is not None:
                history.record_sample(ts, "tablespace_usage_pct", value,
                                      {"tablespace": item["tablespace_name"]})

    def collect_resources(self, cfg: dict[str, Any]) -> None:
        tsm = _rows(oracle.query(queries.Q_SYS_TIME_MODEL, timeout_ms=_MODULE_TIMEOUT * 1000))
        limits = _rows(oracle.query(queries.Q_RESOURCE_LIMIT, timeout_ms=_MODULE_TIMEOUT * 1000))
        sga = _rows(oracle.query(queries.Q_SGAINFO, timeout_ms=_MODULE_TIMEOUT * 1000))
        pga = _rows(oracle.query(queries.Q_PGASTAT, timeout_ms=_MODULE_TIMEOUT * 1000))

        db_cpu_us = 0.0
        for r in tsm:
            if r.get("stat_name") == "DB CPU":
                db_cpu_us = _to_float(r.get("value")) or 0.0
        now_mono = time.monotonic()
        cpu_pct = None
        cpu_seconds_delta = None
        if self._last_db_cpu is not None:
            prev_mono, prev_cpu_s = self._last_db_cpu
            elapsed = now_mono - prev_mono
            cpu_s = db_cpu_us / 1_000_000.0
            if elapsed > 0:
                cpu_seconds_delta = cpu_s - prev_cpu_s
                # Percent of ONE CPU core consumed by DB CPU; can exceed 100
                # on multi-core hosts. Documented, not host CPU%.
                cpu_pct = round(100.0 * cpu_seconds_delta / elapsed, 1)
        self._last_db_cpu = (now_mono, db_cpu_us / 1_000_000.0)

        host_stats = host.container_stats()
        self._detect_restart(host_stats)

        sga_total_mb = sum(_to_float(r.get("mb")) or 0 for r in sga
                           if r.get("name") == "Maximum SGA Size")
        pga_alloc = next((_to_float(r.get("mb")) for r in pga
                          if r.get("name") == "total PGA allocated"), None)
        pga_inuse = next((_to_float(r.get("mb")) for r in pga
                          if r.get("name") == "total PGA inuse"), None)
        resource_limits = {
            r.get("resource_name"): {
                "current_utilization": _to_float(r.get("current_utilization")),
                "max_utilization": _to_float(r.get("max_utilization")),
                "limit_value": _to_float(r.get("limit_value")),
            }
            for r in limits
        }
        ts = _utcnow()
        data = {
            "oracle": {
                "db_cpu_seconds_total": round(db_cpu_us / 1_000_000.0, 3),
                "db_cpu_pct": cpu_pct,
                "db_cpu_pct_source": "V$SYS_TIME_MODEL DB CPU delta / elapsed",
                "sga_max_mb": sga_total_mb or None,
                "pga_allocated_mb": pga_alloc,
                "pga_inuse_mb": pga_inuse,
                "resource_limits": resource_limits,
            },
            "host": host_stats,
            "collected_at": ts,
        }
        history.record_snapshot("resources", "ok", data)
        history.record_samples_batch([
            (ts, "oracle_db_cpu_pct", cpu_pct, {}),
            (ts, "container_cpu_pct", host_stats.get("cpu_percent"), {}),
            (ts, "container_mem_pct", host_stats.get("mem_percent"), {}),
            (ts, "container_mem_used_mb",
             round((host_stats.get("mem_usage_bytes") or 0) / 1048576, 1) or None, {}),
            (ts, "sga_max_mb", sga_total_mb or None, {}),
            (ts, "pga_inuse_mb", pga_inuse, {}),
        ])

    def collect_host(self, cfg: dict[str, Any]) -> None:
        host_stats = host.container_stats()
        disk = host.host_disk()
        ts = _utcnow()
        data = {**host_stats, "disk": disk, "collected_at": ts}
        history.record_snapshot("host", "ok" if host_stats.get("available") else "degraded", data,
                                host_stats.get("error"))
        history.record_sample(ts, "host_disk_free_gb", disk.get("free_gb"), {})

    def collect_invalid_objects(self, cfg: dict[str, Any]) -> None:
        rows = _rows(oracle.query(queries.Q_INVALID_OBJECTS, timeout_ms=_MODULE_TIMEOUT * 1000))
        ts = _utcnow()
        history.set_json("latest_invalid_objects", {"ts": ts, "rows": rows})
        history.record_snapshot("invalid_objects", "ok",
                                {"count": len(rows), "collected_at": ts})
        history.record_sample(ts, "invalid_object_count", len(rows), {})

    def collect_long_queries(self, cfg: dict[str, Any]) -> None:
        warn = int(cfg.get("long_query_warn_seconds", 60))
        rows = _rows(oracle.query(
            queries.Q_LONG_QUERIES, {"warn_seconds": warn},
            timeout_ms=_MODULE_TIMEOUT * 1000,
        ))
        for r in rows:
            r["last_call_et"] = _to_float(r.get("last_call_et"))
            r["sql_text_snippet"] = (r.get("sql_text_snippet") or "")[:500]
        ts = _utcnow()
        history.set_json("latest_long_queries", {"ts": ts, "rows": rows,
                                                 "warn_seconds": warn})
        max_et = max((_to_float(r.get("last_call_et")) or 0 for r in rows), default=0)
        history.record_snapshot("long_queries", "ok",
                                {"count": len(rows), "max_elapsed_seconds": max_et,
                                 "warn_seconds": warn, "collected_at": ts})
        history.record_sample(ts, "long_running_query_count", len(rows), {})
        history.record_sample(ts, "long_running_query_max_seconds", max_et, {})

    # ------------------------------------------------------------------
    def _record_uptime(self, health_row: dict[str, Any]) -> None:
        startup = health_row.get("startup_time")
        uptime_seconds = None
        if startup:
            try:
                st = datetime.fromisoformat(str(startup).replace("Z", "+00:00"))
                if st.tzinfo is None:
                    st = st.replace(tzinfo=timezone.utc)
                uptime_seconds = max(0, int((datetime.now(timezone.utc) - st).total_seconds()))
            except ValueError:
                pass
        history.record_snapshot("uptime", "ok", {
            "startup_time": _iso(startup),
            "instance_uptime_seconds": uptime_seconds,
            "collected_at": _utcnow(),
        })

    def _detect_restart(self, host_stats: dict[str, Any]) -> None:
        rc = host_stats.get("restart_count")
        if rc is None:
            return
        prev_raw = history.get_state("last_container_restart_count", "")
        try:
            prev = int(prev_raw)
        except ValueError:
            prev = rc  # first observation: no baseline, don't alert
        delta = rc - prev
        history.set_state("last_container_restart_count", str(rc))
        history.set_state("last_restart_delta", str(max(delta, 0)))
        history.record_sample(_utcnow(), "container_restart_count", rc, {})

    # ------------------------------------------------------------------
    def _reconcile(self, cfg: dict[str, Any]) -> None:
        snapshot = history.all_latest()
        conn_ok = self._connection_ok(snapshot)
        conn_stats = history.connection_stats(24)
        host_stats = ((snapshot.get("resources") or {}).get("data") or {}).get("host") or {}
        try:
            restart_delta = int(history.get_state("last_restart_delta", "0") or 0)
        except ValueError:
            restart_delta = 0
        lq_payload = history.get_json("latest_long_queries") or {}
        findings = anomaly.evaluate(snapshot, cfg, {
            "connection_ok": conn_ok,
            "long_query_rows": lq_payload.get("rows") or [],
            "connection_classification": self._module_errors.get("health", ""),
            "connection_error": self._module_errors.get("health", ""),
            "connection_stats": conn_stats,
            "host_stats": host_stats,
            "container_restart_delta": restart_delta,
            "module_errors": dict(self._module_errors),
        })
        result = anomaly.reconcile(findings)
        self._last_reconcile = result
        self._audit_transitions(findings, result)

    @staticmethod
    def _connection_ok(snapshot: dict[str, dict[str, Any] | None]) -> bool:
        health = snapshot.get("health")
        return bool(health and health.get("status") == "ok")

    @staticmethod
    def _audit_transitions(findings: list[dict[str, Any]], result: dict[str, Any]) -> None:
        """Signed audit for meaningful incident transitions only — never for
        routine polling or refreshed persistent alerts."""
        by_key = {f["dedupe_key"]: f for f in findings}
        for key in result.get("opened", []):
            f = by_key.get(key)
            if not f:
                continue
            store.add_audit(
                "monitor.alert", "opened",
                f"{f['severity']} {f['title']}",
            )
        for key in result.get("resolved", []):
            alert = history.get_alert_by_key(key)
            title = alert["title"] if alert else key
            severity = alert["severity"] if alert else "?"
            store.add_audit(
                "monitor.alert", "resolved",
                f"{severity} {title}",
            )


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


manager = MonitoringCollector()
