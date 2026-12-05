# ADR-006: Scheduled backups reuse the verified job path; retention deletes only proven dumps

**Status:** accepted · 2026-12-04

## Context

Backups were on demand only. Operators need unattended backups, but a scheduler
that bypasses the verified export path, or a retention policy that deletes
unproven files, would weaken the guarantees the rest of the platform is built
on.

## Decision

A single global schedule is stored in SQLite (`backup_schedule`) and evaluated
by a daemon thread inside the console process every 20 seconds. It submits the
same `backup` job used by manual runs — Data Pump export, non-empty check,
SHA-256 sidecar — through the existing sequential job worker. When `auto_prune`
is enabled, retention runs only after a scheduled backup finishes successfully
and the produced dump's checksum verifies.

Retention (`backups.retention_preview` / `retention_apply`) deletes only `.dmp`
files plus their `.sha256` sidecars and matching `.log` files inside the
backups directory. The SHA-256 sidecar is re-verified immediately before each
unlink, the plan is recomputed at apply time, the newest verified dump is
protected, and apply requires the typed `PRUNE` token and is refused while any
backup or restore job is busy.

## Consequences

- Scheduling adds no new backup code path: a scheduled run is indistinguishable
  from a manual one except for its `trigger` field.
- Deletion is evidence-gated: an unverified, read-only or missing dump is
  reported as protected, never removed.
- The blast radius is bounded to three file types in one directory; Oracle,
  the container and the named volume are never touched.
- Limits are explicit: one interval rule (1–168 h), no cron calendar, no OS
  service, no notifications, no catch-up policy, no off-host copy, and the
  loop dies with the console process. Multiple uvicorn workers are not
  supported (no cross-process lock).

## Alternatives rejected

- **OS-level scheduler (Task Scheduler / service)** — more robust but adds a
  second operational surface outside the audited console; deferred until the
  in-process loop proves insufficient.
- **Cron/calendar rules now** — more expressive than the single-node
  demonstration needs; the interval rule covers the stated requirement.
- **Delete-then-verify or age-based pruning** — simpler but can remove dumps
  whose integrity was never proven; checksum-gating is the point.
- **Trash/archive-before-delete** — doubles storage on a host already below
  the disk guard; permanent deletion of verified-old dumps was accepted.
