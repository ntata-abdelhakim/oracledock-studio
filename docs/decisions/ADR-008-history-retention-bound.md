# ADR-008: Optional history bound extends verified retention to operator artifacts

**Status:** accepted · 2026-12-05

## Context

ADR-006 bounded dump retention to `.dmp` files whose SHA-256 sidecar still
verifies. The backup folder also accumulates operator history that retention
ignored: `restore_*.log` transcripts with `.manifest.json` companions, and
finished rows in the SQLite `jobs` table. Unbounded, these grow forever;
bounded blindly, they could delete evidence of an in-flight or unverified
operation.

## Decision

Each schedule may set `history_keep` (1–500; unset means no history pruning).
When set, the same confirmed retention pass gains a second scope:

- `restore_*` logs and their `.manifest.json` companions inside the backups
  directory, newest-N kept by file time;
- finished job rows (`succeeded`, `failed`, `cancelled`) in SQLite, newest-N
  kept. Queued and running jobs are never deleted.

The preview reports both scopes (`dumps` and `history`), the apply requires
the same typed `PRUNE` token and recomputes the plan immediately before
deleting, and auto-prune applies whichever bounds the schedule configures.
History deletion has no checksum gate because these files carry no sidecar;
safety comes from the path confinement (backups directory only, `restore_*`
pattern only) and the never-touch-active-jobs rule. Audit events are
unchanged — they keep their own 500-row cap.

## Consequences

Operators can bound total archive growth without a second tool. The cost is
a permanent-deletion surface slightly wider than ADR-006's dumps-only scope,
mitigated by the same confirmation, preview and busy-lock gates. Deletions
remain irreversible; there is still no trash or archive step.
