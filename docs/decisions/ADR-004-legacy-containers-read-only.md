# ADR-004: Pre-existing containers are inspected, never managed

**Status:** accepted · 2026-11-16

## Context

Two containers, `oracle-db` and `funny_mccarthy`, existed on the host before
this project. They are unrelated to OracleDock Studio, and their state may
matter to someone else.

## Decision

The platform has exactly one Compose service, `oracledock-oracle`. The two
legacy names appear only in read-only status projections (`status.ps1`,
`doctor.ps1`, console Operations and Overview). There is no start, stop,
restart, recreate or delete path for them anywhere in scripts or console.

## Consequences

- Cleanup commands cannot "tidy up" the wrong container.
- The console communicates the boundary in the Operations UI.
- Evidence files contain only name, status and exit code projections — never a
  full `docker inspect` payload.

## Alternatives rejected

- **Reuse one legacy container as the platform** — inherits unknown state and
  breaks reproducibility.
- **Stop them during testing to free resources** — changes systems outside the
  project's authority.
- **Include them in a cleanup script** — the exact accident this project exists
  to avoid.
