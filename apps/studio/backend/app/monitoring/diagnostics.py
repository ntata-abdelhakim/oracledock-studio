"""Explainable diagnostics for monitoring alerts.

Each rule maps to a deterministic explanation: what was measured, why it
matters, potential causes (explicitly labelled as hypotheses, not confirmed
root causes) and what the operator should inspect next. No external AI
service is involved.
"""
from __future__ import annotations

DIAGNOSTICS: dict[str, dict] = {
    "database_unreachable": {
        "what": "The monitoring connection to Oracle failed.",
        "why": "All Oracle-side metrics are stale or missing while the "
               "database is unreachable; this usually indicates the "
               "container, listener or network path is down.",
        "causes": [
            "Oracle container stopped or restarting",
            "Listener not accepting connections",
            "Host networking or port mapping problem",
            "Oracle instance still starting after a restart",
        ],
        "investigate": [
            "Check container status on the Operations page",
            "Review container logs on the Logs page",
            "Verify the port mapping in .env / compose.yaml",
        ],
        "module": "connections",
    },
    "instance_not_open": {
        "what": "V$DATABASE reports the database is not in OPEN mode.",
        "why": "A mounted, read-only or recovering database cannot serve "
               "normal queries; sessions and monitoring will be degraded.",
        "causes": [
            "Instance recovery in progress after an unclean shutdown",
            "Database mounted but not opened",
            "Datafile or tablespace problem preventing open",
        ],
        "investigate": [
            "Check alert log via container logs",
            "Verify all datafiles are accessible in the volume",
        ],
        "module": "health",
    },
    "tablespace_warning": {
        "what": "A permanent tablespace crossed the warning usage threshold.",
        "why": "The tablespace is approaching its configured capacity "
               "threshold; writes may soon fail if it fills.",
        "causes": [
            "Database data growth",
            "Large imported datasets",
            "Increasing application records",
            "Datafiles approaching their configured maximum size",
        ],
        "investigate": [
            "Inspect tablespace utilization on the Observability page",
            "Review datafile allocation and autoextend settings",
            "Check available host disk space",
            "Evaluate whether capacity planning is required",
        ],
        "module": "tablespaces",
    },
    "tablespace_critical": {
        "what": "A permanent tablespace crossed the critical usage threshold.",
        "why": "The tablespace is at or above the critical threshold; "
               "out-of-space errors are likely without intervention.",
        "causes": [
            "Rapid data growth or a bulk load",
            "Autoextend disabled or maxsize reached",
            "Unexpected large objects (indexes, LOBs, audit data)",
        ],
        "investigate": [
            "Inspect tablespace detail immediately",
            "Identify the largest segments in the tablespace",
            "Plan a datafile resize or add space (manual DBA action)",
        ],
        "module": "tablespaces",
    },
    "excessive_sessions": {
        "what": "Active user session count exceeded the configured warning "
                "threshold.",
        "why": "High session counts can exhaust the PROCESSES/Sessions "
               "resource limit and degrade performance.",
        "causes": [
            "Application connection leak",
            "Connection pool misconfiguration",
            "Unusually high legitimate load",
        ],
        "investigate": [
            "Review the session explorer for the dominant program/user",
            "Check V$RESOURCE_LIMIT processes/sessions utilisation",
            "Look for long-running sessions holding connections",
        ],
        "module": "sessions",
    },
    "long_running_query": {
        "what": "An active session has been executing a call longer than "
                "the warning threshold.",
        "why": "Long-running statements can hold locks, consume resources "
               "and block other work.",
        "causes": [
            "Missing or suboptimal indexes",
            "Large table scans or heavy aggregation",
            "Lock contention with another session",
            "A legitimately long batch/reporting query",
        ],
        "investigate": [
            "Inspect the session and its SQL in the session explorer",
            "Check whether the session is waiting on a lock or IO",
            "Review execution plan if the query is recurring",
        ],
        "module": "long_queries",
    },
    "long_running_query_critical": {
        "what": "An active session has been executing a call longer than "
                "the critical threshold.",
        "why": "Very long-running statements significantly raise the risk "
               "of resource exhaustion and blocking.",
        "causes": [
            "Runaway query or missing index",
            "Lock deadlock not yet resolved",
            "Batch job exceeding its expected window",
        ],
        "investigate": [
            "Identify the session immediately in the session explorer",
            "Check blocking sessions and wait events",
            "Decide whether the work is legitimate before intervening",
        ],
        "module": "long_queries",
    },
    "invalid_objects": {
        "what": "One or more database objects are in INVALID status.",
        "why": "Invalid objects may fail at runtime or indicate a "
               "dependency/schema change that was never recompiled.",
        "causes": [
            "Dependent object changed after this object was compiled",
            "Failed or interrupted DDL",
            "Missing privileges after a grant change",
        ],
        "investigate": [
            "Review the invalid objects list on the Observability page",
            "Check ALL_DEPENDENCIES for broken dependencies",
            "Recompile manually after confirming the cause",
        ],
        "module": "invalid_objects",
    },
    "repeated_connection_failures": {
        "what": "Monitoring connection checks have failed repeatedly.",
        "why": "Repeated failures mean monitoring data is unreliable and "
               "the database may be flapping or under stress.",
        "causes": [
            "Intermittent listener or network issues",
            "Oracle instance restarting repeatedly",
            "Authentication or privilege changes breaking the monitor user",
        ],
        "investigate": [
            "Review connection event history on the Observability page",
            "Check container restart count and logs",
            "Verify MONITOR_SCHEMA_PASSWORD still matches",
        ],
        "module": "connections",
    },
    "container_memory_critical": {
        "what": "Container memory usage exceeded the critical threshold of "
                "its limit.",
        "why": "Oracle inside a memory-constrained container can be OOM-"
               "killed, which is an unclean shutdown and risks recovery.",
        "causes": [
            "SGA/PGA sizing exceeding the container limit",
            "Memory leak in a client process inside the container",
            "Docker Desktop VM memory pressure on the host",
        ],
        "investigate": [
            "Check SGA/PGA settings vs container memory limit",
            "Review docker stats trend on the Observability page",
            "Consider lowering AUTO_MEM or SGA sizing",
        ],
        "module": "resources",
    },
    "container_restart": {
        "what": "The Oracle container restart count increased.",
        "why": "A restart means the database went through an unclean or "
               "planned shutdown; data is safe on the volume but uptime "
               "and in-flight work were interrupted.",
        "causes": [
            "Docker Desktop restart or host reboot",
            "Container OOM kill",
            "Manual docker restart / recreate",
            "Healthcheck failure restart policy",
        ],
        "investigate": [
            "Check container logs around the restart time",
            "Verify instance recovery completed (V$INSTANCE status)",
            "Confirm backups still verify after the restart",
        ],
        "module": "resources",
    },
    "collection_unavailable": {
        "what": "A monitoring module failed to collect data.",
        "why": "Missing privileges or query errors leave gaps in "
               "observability; the affected module reports UNAVAILABLE.",
        "causes": [
            "Missing SELECT grant on a required view",
            "Oracle version difference in view columns",
            "Transient query timeout",
        ],
        "investigate": [
            "Check the collection status panel for the module error",
            "Verify monitoring grants in database/init/sql",
        ],
        "module": "collection",
    },
}


def for_rule(rule: str) -> dict:
    return DIAGNOSTICS.get(rule, {
        "what": "An abnormal condition was detected by the monitoring engine.",
        "why": "The measured value crossed a configured threshold.",
        "causes": ["Threshold may need tuning for this environment"],
        "investigate": ["Review the related monitoring module for details"],
        "module": "overview",
    })
