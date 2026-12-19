"""Tests for the Database Observability Center.

Oracle is always mocked — no test touches a real database. The collector's
oracledb boundary is ``app.monitoring.oracle.query`` / ``ping``.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import store
from app.main import app
from app.monitoring import anomaly, collector, history, oracle
from conftest import login


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        login(test_client)
        yield test_client


@pytest.fixture(autouse=True)
def _clean_monitoring():
    """Reset monitoring tables between tests (same isolated DB as conftest)."""
    store.init_db()
    yield
    with history._connect() as conn:
        for table in ("monitor_snapshots", "monitor_samples",
                      "monitor_alerts", "monitor_alert_events",
                      "monitor_connection_events", "monitor_state",
                      "monitor_settings"):
            conn.execute(f"DELETE FROM {table}")


# ---------------------------------------------------------------------------
# History / settings
# ---------------------------------------------------------------------------
def test_settings_defaults_and_patch() -> None:
    cfg = history.get_settings()
    assert cfg["ts_warn_pct"] == 75.0
    assert cfg["ts_crit_pct"] == 90.0
    assert cfg["long_query_warn_seconds"] == 60

    updated = history.update_settings({
        "ts_warn_pct": 80, "interval_sessions": 45,
        "bogus_key": 1, "retention_days": 999,
    })
    assert updated["ts_warn_pct"] == 80.0
    assert updated["interval_sessions"] == 45
    assert "bogus_key" not in updated
    assert updated["retention_days"] == 90  # clamped


def test_snapshot_and_sample_roundtrip() -> None:
    history.record_snapshot("health", "ok", {"open_mode": "READ WRITE"})
    snap = history.latest_snapshot("health")
    assert snap is not None
    assert snap["status"] == "ok"
    assert snap["data"]["open_mode"] == "READ WRITE"

    history.record_sample("2026-01-01T00:00:00+00:00", "active_sessions", 7.0)
    points = history.snapshot_history("sessions", metric="active_sessions")
    assert points and points[0]["value"] == 7.0


def test_get_json_state() -> None:
    history.set_json("latest_sessions", {"rows": [{"sid": 1}]})
    assert history.get_json("latest_sessions")["rows"][0]["sid"] == 1
    assert history.get_json("missing", {"d": 1}) == {"d": 1}


# ---------------------------------------------------------------------------
# Alert lifecycle
# ---------------------------------------------------------------------------
def _finding(key: str = "tablespace:USERS", severity: str = "WARNING",
             rule: str = "tablespace_warning") -> dict[str, Any]:
    return {
        "dedupe_key": key, "rule": rule, "severity": severity,
        "title": "USERS tablespace utilization 85%", "subject": "USERS",
        "measurement": {"usage_pct": 85.0},
    }


def test_alert_open_dedupe_resolve_reopen() -> None:
    findings = [_finding()]
    r1 = anomaly.reconcile(findings)
    assert r1["opened"] == ["tablespace:USERS"]
    assert r1["resolved"] == []

    # Same finding again -> refreshed, not reopened.
    r2 = anomaly.reconcile(findings)
    assert r2["opened"] == [] and r2["refreshed"] == 1

    alerts = history.list_alerts()
    assert len(alerts) == 1 and alerts[0]["state"] == "OPEN"
    assert alerts[0]["first_seen"] == alerts[0]["last_seen"]

    # Condition clears -> resolved with duration.
    r3 = anomaly.reconcile([])
    assert r3["resolved"] == ["tablespace:USERS"]
    alert = history.get_alert_by_key("tablespace:USERS")
    assert alert["state"] == "RESOLVED"
    assert alert["resolved_at"] is not None
    assert alert["duration_seconds"] is not None
    assert any(e["event"] == "resolved" for e in alert["events"])

    # Recurrence after resolution -> reopened as a new incident.
    r4 = anomaly.reconcile(findings)
    assert r4["opened"] == ["tablespace:USERS"]
    alert = history.get_alert_by_key("tablespace:USERS")
    assert alert["state"] == "OPEN"
    assert alert["resolved_at"] is None
    assert any(e["event"] == "reopened" for e in alert["events"])


def test_acknowledge_alert() -> None:
    anomaly.reconcile([_finding()])
    alert = history.list_alerts()[0]
    updated = history.acknowledge_alert(alert["id"])
    assert updated["state"] == "ACKNOWLEDGED"
    assert updated["acknowledged_at"] is not None
    # Ack again is a no-op (stays ACKNOWLEDGED).
    again = history.acknowledge_alert(alert["id"])
    assert again["state"] == "ACKNOWLEDGED"


def test_anomaly_tablespace_thresholds() -> None:
    snap = {"tablespaces": {"status": "ok", "data": {"permanent": [
        {"tablespace_name": "USERS", "usage_pct": 85.0},
        {"tablespace_name": "SYSTEM", "usage_pct": 95.0},
        {"tablespace_name": "TEMP-ish", "usage_pct": None},
    ]}}}
    cfg = history.get_settings()
    findings = anomaly.evaluate(snap, cfg, {"connection_ok": True})
    rules = {(f["rule"], f["subject"]) for f in findings}
    assert ("tablespace_warning", "USERS") in rules
    assert ("tablespace_critical", "SYSTEM") in rules
    # None pct -> no finding.
    assert all(f["subject"] != "TEMP-ish" for f in findings)


def test_anomaly_tablespace_prefers_risk_over_allocation() -> None:
    """Autoextensible tablespaces near 100% of allocation are not degraded.

    SYSTEM/SYSAUX datafiles are preallocated, so their current allocation is
    routinely full while the autoextend ceiling leaves plenty of headroom.
    Alerts must follow ``risk_pct`` (of the ceiling), not ``usage_pct`` (of the
    current allocation).
    """
    snap = {"tablespaces": {"status": "ok", "data": {"permanent": [
        {"tablespace_name": "SYSTEM", "usage_pct": 98.0, "risk_pct": 12.0},
        {"tablespace_name": "USERS", "usage_pct": 40.0, "risk_pct": 93.0},
    ]}}}
    findings = anomaly.evaluate(snap, history.get_settings(),
                                {"connection_ok": True})
    rules = {(f["rule"], f["subject"]) for f in findings}
    assert ("tablespace_critical", "USERS") in rules
    assert all(subject != "SYSTEM" for _, subject in rules)


def test_anomaly_no_finding_when_metric_missing() -> None:
    """Unavailable modules must not produce anomaly findings."""
    snap = {"tablespaces": {"status": "unavailable", "data": {}, "error": "ORA-00942"}}
    findings = anomaly.evaluate(snap, history.get_settings(), {"connection_ok": True})
    assert not any(f["rule"].startswith("tablespace") for f in findings)
    # But collection_unavailable IS reported via module_errors.
    findings2 = anomaly.evaluate(
        snap, history.get_settings(),
        {"connection_ok": True, "module_errors": {"tablespaces": "ORA-00942"}},
    )
    assert any(f["rule"] == "collection_unavailable" for f in findings2)


def test_anomaly_unreachable_and_instance_not_open() -> None:
    cfg = history.get_settings()
    down = anomaly.evaluate({}, cfg, {"connection_ok": False,
                                      "connection_classification": "listener down"})
    assert any(f["rule"] == "database_unreachable" and f["severity"] == "CRITICAL"
               for f in down)

    snap = {"health": {"status": "ok", "data": {"open_mode": "MOUNTED",
                                              "instance_status": "OPEN"}}}
    findings = anomaly.evaluate(snap, cfg, {"connection_ok": True})
    assert any(f["rule"] == "instance_not_open" for f in findings)


def test_anomaly_long_query_severity() -> None:
    snap = {"long_queries": {"status": "ok", "data": {"queries": [
        {"sid": 10, "sql_id": "a", "last_call_et": 400},
        {"sid": 11, "sql_id": "b", "last_call_et": 90},
        {"sid": 12, "sql_id": "c", "last_call_et": 5},
    ]}}}
    findings = anomaly.evaluate(snap, history.get_settings(), {"connection_ok": True})
    lq = {f["subject"]: f["severity"] for f in findings if f["rule"].startswith("long_running")}
    assert lq["sid=10"] == "CRITICAL"
    assert lq["sid=11"] == "WARNING"
    assert "sid=12" not in lq


# ---------------------------------------------------------------------------
# Collector (mocked Oracle)
# ---------------------------------------------------------------------------
def _fake_query_router(mapping: dict[str, list[dict[str, Any]]]):
    def fake(sql_text: str, params: dict | None = None, timeout_ms: int = 20000):
        for key, rows in mapping.items():
            if key in sql_text:
                return [dict(r) for r in rows]
        return []
    return fake


def test_collector_tick_collects_and_stores(monkeypatch: pytest.MonkeyPatch) -> None:
    c = collector.MonitoringCollector()
    monkeypatch.setattr(oracle, "query", _fake_query_router({
        "v$instance i, v$database d": [{
            "instance_name": "FREE", "host_name": "h", "instance_status": "OPEN",
            "database_status": "ACTIVE", "startup_time": "2026-01-01 00:00:00",
            "version": "26.0", "db_name": "FREE", "open_mode": "READ WRITE",
            "database_role": "PRIMARY", "log_mode": "ARCHIVELOG",
        }],
        "COUNT(*)": [{"total": 12, "background": 8, "user_sessions": 4,
                      "active": 3, "inactive": 1, "blocked": 0, "long_running": 1}],
        "FROM   v$session\nORDER": [{"sid": 1, "serial": 2, "username": "U",
                                     "status": "ACTIVE", "type": "USER",
                                     "machine": "m", "program": "p",
                                     "sql_id": "x", "last_call_et": 100,
                                     "event": None, "blocking_session": None,
                                     "logon_time": None}],
        "dba_tablespaces ts": [{
            "tablespace_name": "USERS", "status": "ONLINE", "contents": "PERMANENT",
            "allocated_gb": 1.0, "allocated_mb": 1024.0, "used_mb": 900.0,
            "free_mb": 124.0, "autoext_count": 1, "max_gb": 2.0,
            "max_bytes": 2147483648.0,
            "allocated_bytes": 1073741824.0, "free_bytes": 130023424.0,
        }],
        "dba_temp_files": [],
        "v$sys_time_model": [{"stat_name": "DB CPU", "value": 5_000_000}],
        "v$resource_limit": [{"resource_name": "sessions",
                              "current_utilization": 10, "max_utilization": 50,
                              "limit_value": 100}],
        "v$sgainfo": [{"name": "Maximum SGA Size", "gb": 1.0, "mb": 1024.0}],
        "v$pgastat": [{"name": "total PGA inuse", "mb": 200.0}],
        "dba_objects": [{"owner": "U", "object_name": "V1", "object_type": "VIEW",
                         "status": "INVALID", "last_ddl_time": None}],
        "v$sql sq": [{"sid": 1, "serial": 2, "username": "U", "status": "ACTIVE",
                      "type": "USER", "sql_id": "x", "last_call_et": 400,
                      "event": None, "machine": "m", "program": "p",
                      "sql_text_snippet": "SELECT * FROM big"}],
    }))
    monkeypatch.setattr(collector.host, "container_stats", lambda: {
        "available": True, "cpu_percent": 12.5, "mem_percent": 40.0,
        "mem_usage": "1GiB", "mem_limit": "4GiB", "restart_count": 0,
        "container_uptime_seconds": 3600, "error": None,
    })
    monkeypatch.setattr(collector.host, "host_disk", lambda: {"free_gb": 50.0})

    # Force every module due.
    c._last_run = {}
    result = c.tick(now_monotonic=1000.0)
    assert "health" in result["ran"]
    assert "sessions" in result["ran"]
    assert "tablespaces" in result["ran"]

    assert history.latest_snapshot("health")["status"] == "ok"
    sessions = history.latest_snapshot("sessions")
    assert sessions["data"]["active"] == 3
    assert history.get_json("latest_sessions")["rows"][0]["sid"] == 1

    ts_data = history.latest_snapshot("tablespaces")["data"]
    users = ts_data["permanent"][0]
    assert users["usage_pct"] == pytest.approx(87.9, abs=0.2)
    # The 2 GB autoextend ceiling drops the real risk below the 75% warning.
    assert users["risk_pct"] == pytest.approx(43.9, abs=0.3)
    assert users["max_possible_mb"] == pytest.approx(2048.0, abs=1.0)
    assert not any(a["rule"].startswith("tablespace") for a in history.list_alerts())
    assert users["contents"] == "PERMANENT"

    # Long query 400s >= crit(300) -> CRITICAL alert opened.
    lq = history.get_json("latest_long_queries")
    assert lq["rows"][0]["last_call_et"] == 400
    alerts = history.list_alerts()
    assert any(a["rule"] == "long_running_query_critical" for a in alerts)

    # Second tick: nothing due -> no duplicate work.
    result2 = c.tick(now_monotonic=1005.0)
    assert result2["ran"] == []


def test_collector_module_failure_is_isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    c = collector.MonitoringCollector()

    def flaky(sql_text: str, params=None, timeout_ms=20000):
        if "v$instance" in sql_text:
            raise oracle.MonitorUnavailable("listener/network unreachable")
        if "COUNT(*)" in sql_text:
            return [{"total": 1, "background": 0, "user_sessions": 1,
                     "active": 1, "inactive": 0, "blocked": 0, "long_running": 0}]
        return []

    monkeypatch.setattr(oracle, "query", flaky)
    monkeypatch.setattr(collector.host, "container_stats",
                        lambda: {"available": False, "error": "docker down"})
    c._last_run = {}
    result = c.tick(now_monotonic=2000.0)
    # health failed so it is absent from 'ran' (successes only) but its
    # snapshot records the failure; other modules still ran.
    assert "health" not in result["ran"]
    assert "sessions" in result["ran"]
    assert history.latest_snapshot("health")["status"] == "unavailable"
    assert history.latest_snapshot("sessions")["status"] == "ok"  # unaffected
    # Connection failure recorded + unreachable alert opened.
    stats = history.connection_stats(24)
    assert stats["failed"] >= 1
    alerts = history.list_alerts()
    assert any(a["rule"] == "database_unreachable" for a in alerts)


def test_oracle_error_classification() -> None:
    class ORA(Exception):
        code = 1017
    assert "authentication" in oracle.classify(ORA("ORA-01017: bad password"))

    class ORA2(Exception):
        code = 12541
    assert "listener" in oracle.classify(ORA2("ORA-12541: TNS no listener"))

    class ORA3(Exception):
        code = 942
    assert "privileges" in oracle.classify(ORA3("ORA-00942: table or view does not exist"))

    class ORA4(Exception):
        code = 999
    msg = oracle.classify(ORA4("weird"))
    assert "weird" in msg and len(msg) < 300


def test_monitor_unavailable_without_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oracle, "configured", lambda: False)
    oracle.close_pool()
    with pytest.raises(oracle.MonitorUnavailable):
        oracle.get_pool()
    oracle.close_pool()


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
def test_monitoring_api_endpoints(client: TestClient) -> None:
    for path in ("/api/monitoring/overview", "/api/monitoring/health",
                 "/api/monitoring/sessions", "/api/monitoring/tablespaces",
                 "/api/monitoring/resources", "/api/monitoring/uptime",
                 "/api/monitoring/invalid-objects", "/api/monitoring/long-queries",
                 "/api/monitoring/connections", "/api/monitoring/alerts",
                 "/api/monitoring/collection-status", "/api/monitoring/settings",
                 "/api/monitoring/history?module=health"):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} -> {resp.status_code}: {resp.text[:200]}"


def test_monitoring_alert_ack_api(client: TestClient) -> None:
    anomaly.reconcile([_finding(key="api:test")])
    alerts = history.list_alerts()
    target = next(a for a in alerts if a["dedupe_key"] == "api:test")
    resp = client.post(f"/api/monitoring/alerts/{target['id']}/acknowledge", json={})
    assert resp.status_code == 200
    assert resp.json()["state"] == "ACKNOWLEDGED"
    assert "diagnostics" in resp.json()
    # 404 + 409 paths
    assert client.post("/api/monitoring/alerts/999999/acknowledge", json={}).status_code == 404
    assert client.get("/api/monitoring/alerts/999999").status_code == 404


def test_monitoring_settings_patch_api(client: TestClient) -> None:
    resp = client.patch("/api/monitoring/settings",
                        json={"thresholds": {"ts_warn_pct": 70},
                              "intervals": {"interval_health": 20}})
    assert resp.status_code == 200
    assert resp.json()["values"]["ts_warn_pct"] == 70.0
    # Audit event recorded.
    audit = client.get("/api/audit?limit=50").json()
    actions = [e["action"] for e in (audit.get("events") or audit if isinstance(audit, list) else audit.get("events", []))]
    assert "monitor.settings" in str(audit)


def test_monitoring_history_rejects_unknown_module(client: TestClient) -> None:
    resp = client.get("/api/monitoring/history?module=bogus")
    assert resp.status_code == 400


def test_no_secrets_in_monitoring_responses(client: TestClient) -> None:
    anomaly.reconcile([_finding(key="secret:test")])
    secret = "Sup3rSecretMonitorPwd!"
    for path in ("/api/monitoring/overview", "/api/monitoring/alerts",
                 "/api/monitoring/connections", "/api/monitoring/settings"):
        body = client.get(path).text
        assert secret not in body
        assert "IDENTIFIED BY" not in body
        assert "ORA-01017" not in body or "credentials rejected" in body


def test_oracle_query_normalises_uppercase_column_names(monkeypatch: pytest.MonkeyPatch) -> None:
    """Oracle returns unquoted aliases in upper case; the contract is lower case.

    Every collector module reads lower-case keys, so a missing normalisation
    here silently blanks every metric even with valid credentials.
    """
    class FakeCursor:
        description = [("INSTANCE_NAME", None), ("DB_CPU", None)]
        arraysize = 0

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, *args, **kwargs):
            return None

        def fetchall(self):
            return [("FREE", 42)]

    class FakeConnection:
        call_timeout = 0

        def cursor(self):
            return FakeCursor()

    @contextmanager
    def fake_connection():
        yield FakeConnection()

    monkeypatch.setattr(oracle, "connection", fake_connection)
    rows = oracle.query("SELECT 1 AS x FROM dual")
    assert rows[0]["instance_name"] == "FREE"
    assert rows[0]["db_cpu"] == 42
    assert "INSTANCE_NAME" not in rows[0]
    assert rows[0]["_duration_ms"] >= 0
