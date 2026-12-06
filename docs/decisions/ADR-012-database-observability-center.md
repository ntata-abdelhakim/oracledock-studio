# ADR-012: Database Observability Center — dedicated monitor user, sampled storage, explainable alerts

**Status:** accepted · 2026-12-06

## Context

The console could operate and prove backups, but it could not *watch* the
database: no session visibility, no tablespace trends, no alerting. The
spec required real measured data, explainable anomalies, bounded history and
strict read-only behaviour — inside the existing single-machine architecture.

## Decision

**Dedicated least-privilege monitor user.** Oracle-side metrics connect as
`ORACLEDOCK_MONITOR` (created by `00_bootstrap.sh` only when
`MONITOR_SCHEMA_PASSWORD` is set), with `CREATE SESSION` plus `SELECT` on an
explicit list of `V$*` and `DBA_*` views. `ORACLEDOCK_DEMO` is untouched and
never receives DBA or monitoring grants. When the password is unset every
Oracle module reports `UNAVAILABLE` with the reason — host/container metrics
still collect.

**Single collector thread.** `app/monitoring/collector.py` mirrors the
scheduler pattern: one daemon thread, per-module intervals (30 s health /
sessions / resources / long queries, 60 s tablespaces, 300 s invalid
objects), sequential non-overlapping runs, per-module failure isolation,
clean shutdown via the FastAPI lifespan.

**Snapshots + samples split.** Small per-cycle payloads go to
`monitor_snapshots`; high-volume row data (session rows, invalid objects,
long queries) is kept only as the *latest* payload in `monitor_state`, while
`monitor_samples` stores the numeric time series used for charts. This keeps
`studio.db` bounded; `monitor_*` rows older than `retention_days` (default 7)
are pruned hourly.

**Deterministic anomaly engine.** `anomaly.py` evaluates fixed rules against
latest snapshots and reconciles them with persisted alerts keyed by
`dedupe_key`: repeats refresh `last_seen` (no duplicates), disappearance
resolves with a duration, recurrence after resolution reopens as a new
incident. `diagnostics.py` attaches what/why/potential-causes/investigate
text per rule — hypotheses are labelled as such, never claimed as root cause.
Alert open/resolve transitions are written to the signed audit trail;
routine polling is not.

**Honest metric provenance.** Oracle DB CPU is `V$SYS_TIME_MODEL` delta per
wall second (percent of one core — explicitly not host CPU%). Container CPU /
memory come from read-only `docker stats --no-stream` / `inspect`. Every API
response carries `collected_at`, `status` and `stale` so the UI can never
mistake old data for live data.

## Consequences

- The feature works fully degraded: with Docker or Oracle down, the page
  renders `UNAVAILABLE`/`CRITICAL` states and the unreachable alert fires —
  verified live with the engine stopped.
- Missing grants surface as per-module `UNAVAILABLE` + `collection_unavailable`
  alerts instead of silent empty dashboards.
- Cost is bounded: ~6 short queries per 30 s plus two docker CLI calls;
  frontend polls stored snapshots, never triggers Oracle queries.
- Session kill/compile/resize primitives deliberately do not exist.
