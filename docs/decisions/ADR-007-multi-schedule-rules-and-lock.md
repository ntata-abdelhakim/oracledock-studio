# ADR-007: Multiple named schedules with rule kinds, catch-up policy and a cross-process lock

**Status:** accepted · 2026-12-05

## Context

ADR-006 shipped a single global interval schedule. Operators asked for the
missing scheduling surface: more than one schedule, calendar-style rules
("run at 02:00", "weekdays only"), control over missed runs after downtime,
explicit skip/run-now actions, and protection against double-firing if more
than one console process or worker ever runs against the same state.

## Decision

`backup_schedule` (single row) was replaced by `backup_schedules`, one row per
named schedule. Each row carries `name`, `kind` (`interval`, `daily`,
`weekly`), its rule fields (`interval_hours`, `run_at`, `days_of_week`),
`enabled`, `retention_keep`, `auto_prune`, `catch_up` (`run` or `skip`),
`next_run_at` and last-run fields. A migration preserves the original row's
settings and history as a schedule named `default`.

`scheduler.next_occurrence(schedule, after)` computes the next fire time
purely from the rule, so daily and weekly schedules fire at a wall-clock UTC
time on the chosen days rather than drifting by interval arithmetic. The
daemon thread still wakes every 20 seconds but now holds a cross-process
SQLite lock for the whole tick; a second process that cannot take the lock
skips the tick instead of double-firing. Scheduled runs still submit the same
verified `backup` job through the single sequential worker, so at most one
scheduled backup is in flight and a second due schedule simply waits.

`catch_up` decides what an overdue schedule does: `run` fires as soon as a
tick finds it due; `skip` advances `next_run_at` without firing, but only
when the lateness exceeds one full period — a briefly delayed tick never
silently drops a run. Run-now submits the backup immediately without
resetting the schedule's cadence; skip-next recomputes `next_run_at` past
the upcoming occurrence. Schedule CRUD is exposed at
`/api/backups/schedules` with duplicate names rejected (409) and unknown
fields refused.

## Consequences

- Scheduling is now expressive enough for real cadence needs (nightly at a
  fixed time, weekday-only windows) while staying a small, auditable rule
  engine — no cron parser, no OS dependency.
- The lock makes the scheduler safe against accidental second processes;
  it does not make the console a service — closing the app still stops
  backups.
- Catch-up policy is explicit per schedule instead of implicit "fire on next
  tick", and is recorded in the audit trail when a missed run is skipped.
- Limits remain: no cron expressions, no per-schema targeting, no
  notifications, no off-host copy, and the loop still lives in the console
  process.

## Alternatives rejected

- **Full cron expressions** — a parser and validator for marginal gain over
  interval/daily/weekly on a single-node demo platform.
- **Per-schema or per-target schedules** — the backup job exports the whole
  demo schema today; per-target rules would require per-target job kinds
  first.
- **File-based or OS mutex** — the SQLite lock reuses the existing state
  database, works across processes on the same host, and needs no extra
  infrastructure.
- **Queue every missed occurrence** — after long downtime that would fire a
  burst of backups; firing once (run) or skipping (skip) is the safer
  default.
