# Threat model — OracleDock Studio

**Scope:** the local platform (`oracledock-oracle`), the loopback console on
`127.0.0.1:8090`, and the operator scripts. This is a single-user workstation
model. It is not a production web-service threat model.

## Trust boundaries

```text
Untrusted-ish local browser
        │  JSON requests, typed tokens only
        ▼
FastAPI console (127.0.0.1:8090)      ← no Docker socket, no cleartext password
        │  fixed wrappers, one worker
        ▼
PowerShell scripts → Docker CLI → Oracle 26ai Free (127.0.0.1:1521)
        │
        ▼
Named volume oracledock_oracle_data    ← the only persistent state
```

Anything outside this diagram (other local processes, the Docker daemon itself,
and the host filesystem) is trusted. A process with host or Docker access can
bypass every console control; the project does not claim otherwise.

## Threats and controls

| Threat | Mitigation | Verification | Residual risk |
|---|---|---|---|
| Browser submits an arbitrary Docker command | No socket in the browser; named operations only; fixed wrappers; one-job queue | `doctor.ps1` safety check; Playwright asserts no `POST /api/ops/*` without the token | A bug inside an allowed wrapper is still reachable |
| SQL mutation or accidental write | `sqlglot` allowlist, single statement, `SET TRANSACTION READ ONLY`, demo-schema privileges, row cap | Playwright check rejects `DELETE FROM employees` with HTTP 400; 120 backend tests (guard, audit, schedules, retention, API) | A privilege misconfiguration would weaken the database boundary |
| Accidental volume deletion | No removal/prune primitive in scripts or console; `down -v` and volume removal explicitly excluded | CI hygiene scan; `doctor.ps1` safety check; persistence test proves recreate without removal | An operator with a shell can still run destructive Docker commands manually |
| Damage to legacy containers | `oracle-db` and `funny_mccarthy` have no lifecycle path; name/status projection only | `doctor.ps1` read-only projection; console Operations panel | External tooling can still modify them |
| Secret leakage | `.env` git-ignored and server-side; API returns `password_configured`; redacted evidence; temporary parfiles | CI hygiene scan; connection probe returns timings only | Full host access exposes `.env` as expected |
| Console exposed beyond the host | Loopback binding; no auth/TLS because there is no network surface | `doctor.ps1` checks port binding; runtime test asserts loopback listener | Port forwarding or reverse proxy invalidates the model; auth/TLS/CSRF required first |
| Dump path traversal | Dump names validated against the backup directory; downloads resolve inside it | Backend tests and backup listing check | Symlink attacks on the host directory are out of scope |
| CSRF from a local page | No cookies or sessions; JSON mutations require typed tokens validated server-side | Operations browser check asserts the confirm button stays disabled without the token | A local process able to reach 8090 can still attempt requests |
| Stale or misleading live status | Loading placeholders instead of zero counts; cached status refresh with a lock; degraded signal when DB reconnects | Browser checks wait for real API responses and live rows | First cold status call can still take several seconds |
| Unverified backup | SHA-256 checksums, isolated restore, table/row parity, restore logs | 19-test gate recorded in `docs/evidence/tests.txt` | Point-in-time recovery and corrupt-dump handling are not tested |
| Retention deletes the wrong or unverified dump | Only `.dmp` + sidecar + `.log` inside the backups directory; SHA-256 re-verified immediately before removal; plan recomputed at apply; `PRUNE` token; blocked while a job is busy; newest verified dump protected; files quarantined in `.trash/` for a configurable TTL before purge | `test_backup_schedule.py` covers verified-only deletion, path safety, trash move/purge and busy-block; live preview exercised | Trash TTL is finite — purged files are unrecoverable; scheduling and retention are bound to the console process |
| Notification webhook leaks job metadata | Payload is minimal (job id, kind, status, summary, duration); http/https only; operator-configured URL; 5 s timeout on a daemon thread | `test_notify.py` covers payload shape, disabled state, non-http rejection and audited delivery failure | The endpoint sees job metadata in cleartext; there is no signing, retry or TLS enforcement beyond the operator's URL |

## Assumptions

1. The workstation is single-user and the loopback interface is trusted.
2. Docker Desktop is configured as declared in `compose.yaml`; the host is not
   shared with untrusted containers that can reach the daemon.
3. `.env` is populated with real values and remains untracked.
4. The named volume, not the container layer, is the only database state.

## Explicitly out of scope

- Authentication, TLS, role separation and CSRF tokens for a remotely exposed
  service.
- High availability, failover, RAC or Data Guard.
- Dump encryption and verified off-host storage. The optional
  `ORACLEDOCK_BACKUP_COPY_DIR` replicates verified dumps to an
  operator-chosen directory, but the console cannot prove that target is
  off-host, encrypted or immutable. The in-process scheduler
  (interval/daily/weekly rules, catch-up policy, cross-process lock),
  checksum-gated retention with `.trash/` quarantine, and the optional
  best-effort job webhook are in scope but are not a substitute for
  OS-level scheduling, signed retries or off-host copies.
- Hardening the host, Docker daemon or other containers.
- Testing the image's first-ever boot path or password-policy branches.

Related decisions: [docs/decisions/](decisions/README.md). Evidence:
[`doctor.txt`](evidence/doctor.txt), [`e2e.txt`](evidence/e2e.txt),
[`tests.txt`](evidence/tests.txt).
