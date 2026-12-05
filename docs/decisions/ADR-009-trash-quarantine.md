# ADR-009: Retention quarantines files in `.trash/` before purge

**Status:** accepted · 2026-12-05

## Context

ADR-006 made retention permanent: a verified dump, its sidecar, its log and
(under ADR-008) restore-history artifacts were unlinked immediately after the
`PRUNE` confirmation. A mistaken keep count, a misunderstood preview, or a
bug in plan recomputation had no undo — the evidence was simply gone.

## Decision

File removals in `retention_apply` and `_history_apply` now go through
`_discard_file`: when `ORACLEDOCK_BACKUP_TRASH` is enabled (default), each
file is moved — a same-volume rename, so no extra disk space is needed — into
`<backups>/.trash/` with a UTC-timestamped unique name. `shutil.move` preserves
the original mtime, which is what the purge uses.

`purge_trash()` runs at the start of every apply and permanently deletes
`.trash` entries older than `ORACLEDOCK_BACKUP_TRASH_DAYS` (default 7). The
apply result reports `trashed_count`, `trash_dir` and `trash_purged`. Setting
`ORACLEDOCK_BACKUP_TRASH=0` restores the old permanent-delete behaviour for
operators who want immediate space reclamation.

Finished job rows are exempt: they are SQLite rows, not files, so
`store.prune_jobs` still deletes them outright. Audit events are untouched.

## Consequences

A bad retention apply is recoverable for the TTL window by moving files back
out of `.trash/`. The cost is delayed space reclamation — trashed dumps still
consume volume space until purge — which the existing disk guard already
accounts for since it measures real free space. Deletion is still ultimately
permanent; there is no off-host archive.
