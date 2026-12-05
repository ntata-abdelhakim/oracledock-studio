# Architecture decision records

Short records of the choices that shape OracleDock Studio. Each ADR states the
context, the decision, its consequences and the alternatives that were rejected.
They describe why the system is built this way, not how to use it.

| ADR | Decision |
|---|---|
| [001](ADR-001-named-volume-only.md) | One named volume is the only persistent state |
| [002](ADR-002-loopback-console.md) | The console is loopback-only and unauthenticated |
| [003](ADR-003-read-only-sql.md) | The SQL workbench accepts read-only SELECT statements only |
| [004](ADR-004-legacy-containers-read-only.md) | Pre-existing containers are inspected, never managed |
| [005](ADR-005-no-destructive-primitives.md) | No destructive Docker primitive is exposed anywhere |
| [006](ADR-006-scheduled-backups-and-retention.md) | Scheduled backups reuse the verified job path; retention deletes only proven dumps |
| [007](ADR-007-multi-schedule-rules-and-lock.md) | Multiple named schedules with interval/daily/weekly rules, catch-up policy and a cross-process lock |
| [008](ADR-008-history-retention-bound.md) | Optional `history_keep` bound extends retention to restore logs and finished job rows |
| [009](ADR-009-trash-quarantine.md) | Retention quarantines files in `.trash/` before TTL purge |
| [010](ADR-010-job-webhook-notifications.md) | Optional outbound webhook notifies on terminal job status |
| [011](ADR-011-offsite-dump-replication.md) | Verified dump replication to an operator-configured copy directory |

The records are deliberately small. If a future change reverses one of them,
add a new ADR rather than rewriting history.
