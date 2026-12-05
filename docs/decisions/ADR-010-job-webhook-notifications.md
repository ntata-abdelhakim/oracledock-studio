# ADR-010: Optional outbound webhook for terminal job status

**Status:** accepted · 2026-12-05

## Context

The scheduler gap list called for notifications. The console is loopback-only
and unauthenticated by design, so inbound channels (email polling, Slack app)
would require credentials and new trust surface. Operators still need to know
when a scheduled backup fails while the console is closed or unattended.

## Decision

`ORACLEDOCK_NOTIFY_WEBHOOK` accepts an http/https URL. When set, every job
that reaches a terminal state (`succeeded`, `failed`, `cancelled`,
`interrupted`) triggers a best-effort POST of a minimal JSON event —
`job.finished` with job id, kind, status, summary, duration and timestamp —
from a daemon thread with a 5-second timeout, so a slow or unreachable
endpoint can never stall the single job worker. Delivery failures are
audit-logged as `notify.failed`; the job result is unaffected. Non-http(s)
schemes and unset configuration are silent no-ops. There is no retry queue,
payload signing or per-event filtering.

## Consequences

Any webhook-compatible receiver (ntfy, a small HTTP listener, a CI hook)
can alert on backup outcomes without the console gaining credentials or an
inbound listener. The residual risk is metadata exposure to the configured
endpoint — the payload deliberately excludes dump contents, paths beyond the
summary, and secrets — and the absence of delivery guarantees, which is
acceptable for an operations hint but not for compliance alerting.
