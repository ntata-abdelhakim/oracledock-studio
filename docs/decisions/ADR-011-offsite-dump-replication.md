# ADR-011: Verified dump replication to an operator-configured copy directory

**Status:** accepted · 2026-12-05

## Context

Every prior backup guarantee ends at the backups directory on the same
volume: retention prunes it, `.trash` quarantines it, and a disk failure
takes it all. The gap list called for off-host copies, but the console has
no cloud credentials, no encryption key management and no way to prove a
destination is genuinely off-host.

## Decision

`ORACLEDOCK_BACKUP_COPY_DIR` names any writable directory — a NAS/UNC share,
a second disk, a synced folder. After a backup job succeeds, the console
calls `backups.replicate_dump`: the source `.dmp` must re-verify against its
`.sha256` sidecar before anything is copied, the `.dmp` copy is re-hashed
afterwards (a truncated transfer is reported, not trusted), and the sidecar
copy is byte-compared to the source. The outcome is audit-logged as
`backup.replicate`; a replication failure never fails the backup job itself.
Unset means no replication — the feature is strictly opt-in.

The copy target deliberately lives outside the backups directory so
retention and `.trash` can never prune the only surviving copy.

## Consequences

A single env var gives operators an off-volume (and potentially off-host)
copy without new dependencies, credentials or listeners. What it cannot do
is prove the target is remote, encrypted or immutable — that remains an
operator and infrastructure responsibility, stated as a residual risk in
the threat model. There is no cloud upload, client-side encryption or
re-verification schedule for older copies.
