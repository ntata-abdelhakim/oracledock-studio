# ADR-001: One named volume is the only persistent state

**Status:** accepted · 2026-11-16

## Context

The host already carried unrelated Docker containers and a limited WSL2 disk.
Database files needed to survive container replacement without making cleanup
ambiguous or relying on a host bind mount.

## Decision

Mount `oracledock_oracle_data` at `/opt/oracle/oradata`. Every other mount is
read-only (bootstrap SQL, health scripts, backup folder). No other path in the
project is durable state. Persistence is proved by inserting a marker into
`PERSISTENCE_LOG`, running `docker compose up -d --force-recreate`, and finding
the same marker after reconnect.

## Consequences

- Container identity may change freely; data does not.
- Backup and restore operate on Oracle dumps, not on volume snapshots.
- The volume name is a stable contract used by scripts, console status and CI.
- Removing the volume would destroy the database, so no script or endpoint
  offers that operation.

## Alternatives rejected

- **Host bind mount** — easier to inspect, but invites direct host edits and
  makes Docker the owner of a user-visible directory.
- **Container writable layer** — lost on recreate; fails the central guarantee.
- **Volume plus bind mount** — two sources of truth and unclear recovery path.
