# ADR-002: The console is loopback-only and unauthenticated

**Status:** accepted · 2026-11-16

## Context

The operator console needs to expose live status and a small set of audited
actions. The host is a local workstation; there is no requirement for remote
operators, shared accounts or multi-tenancy.

## Decision

Bind FastAPI to `127.0.0.1:8090`. The Oracle listener is likewise published on
`127.0.0.1:1521`. The browser receives no Docker socket and no database
password; the backend holds configuration server-side and exposes only
`password_configured`. No login, session or TLS is implemented because there is
no network surface to authenticate.

## Consequences

- Local browsers can use the console with no setup.
- The absence of authentication is a stated boundary, not an oversight.
- Port forwarding, a reverse proxy or LAN binding would invalidate the model.
  Those changes require auth, TLS, CSRF protection and role separation first.
- `doctor.ps1` checks the loopback binding on every preflight run.

## Alternatives rejected

- **Authenticated web app** — real cost, no local threat to mitigate, and it
  would imply remote use that this project does not claim.
- **Bind to `0.0.0.0` for convenience** — turns an unauthenticated operator
  surface into a remotely reachable one.
- **Browser-held credentials** — would move secrets into the SPA and history.
