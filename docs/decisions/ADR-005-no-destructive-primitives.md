# ADR-005: No destructive Docker primitive is exposed anywhere

**Status:** accepted · 2026-11-16

## Context

Docker makes irreversible actions look like ordinary commands. A single
cleanup command can remove the only copy of the database or an unrelated
container.

## Decision

Scripts, console actions and documentation exclude volume removal, prune
commands and `compose down` with volume deletion. Serious actions require typed
tokens (`STOP`, `RESTART`, `RECREATE`, `RESTORE`, `FULL`, `PRUNE`) that the API validates
server-side. Recreate is scoped to `--force-recreate` on the project service.
Restore targets the isolated `_RESTORE` schema by default. CI hygiene scans
scripts for destructive tokens; `doctor.ps1` re-checks the same invariant on
the host.

## Consequences

- Safety is structural: there is no endpoint or script that performs the
  forbidden action, even if a user asks for it.
- Typed confirmation proves intent without relying on a browser dialog.
- The full test gate is opt-in because it recreates the container.
- An operator with a shell can still run arbitrary Docker commands; this
  project does not claim to constrain the host outside its own surface.

## Alternatives rejected

- **General Docker command endpoint** — convenient, unbounded and impossible
  to audit meaningfully.
- **UI-only confirmation** — trivially bypassed by a direct API request.
- **A convenience cleanup script** — reintroduces the exact class of accident
  the project is designed to prevent.
