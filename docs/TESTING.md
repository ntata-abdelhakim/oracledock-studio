# Testing

## Test matrix

| Suite | Asserts | Default | Mutates state |
|---|---|---|---|
| `test_database_connection.py` | DSN reachability, demo identity, PDB context, version >= 23, container healthy, port bound to loopback | runs | no |
| `test_initialization.py` | 5 tables, >= 5 PKs / FKs, >= 5 indexes, seed counts, joins, `&` literal, tablespace, manager hierarchy, `PERSISTENCE_LOG` insert | runs | temporary rows only |
| `test_persistence.py` | `/opt/oracle/oradata` is the named volume; marker survives `--force-recreate`; container ID changes; volume still exists | opt-in | recreates container |
| `test_backup_restore.py` | export succeeds and is non-empty; import into `_RESTORE` matches source row counts | opt-in | writes dump, adds schema |
| `apps/studio/frontend/e2e/console.spec.ts` | 17 live browser behaviours, including SQL guard, typed-token dialog, restore proof, backup schedule, retention preview, audit chain and signed bundle export | console running | none |
| `scripts/doctor.ps1` | Docker, `.env`, Compose, digest, volume, health, loopback, legacy, safety, disk, evidence | any time | none |

Not covered (documented gaps):

- The image's *first-ever boot* path (prebuilt database copied into an empty
  volume) runs once per fresh volume and is not re-executed by the suite.
- Password-policy branches in the bootstrap are not exercised by tests.
- `--replace` restore mode is intentionally not automated (destructive).
- Legacy containers are not tested.
- The browser suite covers 17 representative flows in installed Chrome; it is
  not a cross-browser matrix or an exhaustive page-state machine.

## Prerequisites

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\scripts\start.ps1
```

The tests need a healthy container and a `.env` with real values; they never
read the admin password (thin mode cannot connect `AS SYSDBA`).

## Running

```powershell
.\scripts\test.ps1                                  # safe suites
.\scripts\test.ps1 -IncludePersistence              # + volume proof
.\scripts\test.ps1 -IncludeBackupRestore            # + Data Pump round trip
.\scripts\test.ps1 -IncludePersistence -IncludeBackupRestore

# With the console running: no lifecycle, backup or restore actions
.\scripts\e2e.ps1
.\scripts\doctor.ps1
```

Direct invocation (after exporting `.env` into the environment):

```powershell
$env:DEMO_SCHEMA_PASSWORD = '<value>'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

`scripts/test.ps1` always sets `ORACLEDOCK_RUN_PERSISTENCE` and
`ORACLEDOCK_RUN_BACKUP_TESTS` to `0` or `1`, so stale shell variables cannot
enable the destructive suites by accident. Tests that are not enabled raise
`unittest.SkipTest` and appear as skipped, not passed.

## Runtime results (2026-11-16)

Captured against the live database on the audited Windows 11 host:

| Run | Command | Result |
|---|---|---|
| Safe suites | `.\scripts\test.ps1` | 16 passed, 2 opt-in suites skipped, 30 s |
| Persistence | `.\scripts\test.ps1 -IncludePersistence` | 18 passed; marker survived `--force-recreate`, container ID changed |
| Full gate | `.\scripts\test.ps1 -IncludePersistence -IncludeBackupRestore` | 19 passed in 992 s; restore `src_rows=12 dst_rows=12 src_tables=5 dst_tables=5` |

The full gate was run on a freshly dropped `ORACLEDOCK_DEMO_RESTORE` schema so
the Data Pump import created every table and inserted every row before
verification. The captured log is `docs/evidence/tests.txt`.

## Browser and preflight results (2026-11-22)

| Run | Command | Result |
|---|---|---|
| Browser checks | `.\scripts\e2e.ps1` | 11 passed in 50.9 s; exit 0; evidence in `docs/evidence/e2e.txt` |
| Read-only preflight | `.\scripts\doctor.ps1` | 12 PASS · 1 WARN · 0 FAIL (snapshot at the time) |

The browser suite uses the installed Chrome binary through Playwright. It
asserts live status, theme toggle, command palette, schema and data pages, the
sample SELECT, rejection of `DELETE FROM employees` with HTTP 400, the typed
operations token guard, backup checksums, the connection probe and mobile
layout. The Operations check records requests and asserts that no
`POST /api/ops/*` is sent. It never runs a lifecycle, backup or restore action.

The preflight checks the same safety contract from the host side: it reads
`.env` presence and git-ignore status, Compose validity, digest pinning, the
named volume, container health, loopback binding, legacy-container projection,
destructive-token scan, disk headroom, backup count, console response and
browser evidence. It changes nothing and prints no credentials or full
`docker inspect` payload. Its one warning is 1.89 GB free disk space, below the
10 GB guard.

## Milestone 2 verification (2026-12-03)

Milestone 2 adds backup integrity verification, per-table restore proof and
structured job results. Captured on the same live host:

| Run | Command | Result |
|---|---|---|
| Backend unit and API suite | `python -m pytest -q` in `apps/studio/backend` | 65 passed in 2.6 s |
| Frontend production build | `npm run build` | `tsc` and Vite build succeeded |
| Browser checks | `npm run test:e2e` | 14 passed |
| Read-only preflight | `scripts/doctor.ps1` | 13 PASS · 0 WARN · 0 FAIL |
| Live non-destructive restore | `POST /api/backups/restore` | 5/5 tables, 39 rows, `rows_matched=true`, manifest written |

The live restore read row counts from the dump's own Data Pump import log and
compared them with every table in `ORACLEDOCK_DEMO_RESTORE`. The live
`ORACLEDOCK_DEMO` schema and the named volume were not modified, and no
pre-restore backup was created.

The suite also exposed a real defect that is now fixed: the default path used
`table_exists_action=skip`, so a second restore into the reused verification
schema imported nothing, and verification compared against the live source,
which drifts as the console writes `PERSISTENCE_LOG` rows. The script now always
uses `replace` inside the target schema and compares target counts with the
dump's recorded counts. The run that failed before the fix is preserved as
evidence (`row count mismatch: PERSISTENCE_LOG`) and the next run passed.

## Milestone 3 verification (2026-12-03)

Milestone 3 adds a tamper-evident audit trail, chain verification and a dedicated
Audit page. Captured on the same live host after the M2 runs:

| Run | Command | Result |
|---|---|---|
| Backend unit and API suite | `python -m pytest -q` in `apps/studio/backend` | 71 passed |
| Frontend production build | `npm run build` | `tsc` and Vite build succeeded |
| Browser checks | `npm run test:e2e` | 15 passed in 1.1 m |
| Read-only preflight | `scripts/doctor.ps1` | 13 PASS · 0 WARN · 0 FAIL |
| Live chain verification | `GET /api/audit/verify` | `valid=true`, hashed events present, 29 legacy rows labelled |

`test_audit.py` proves the chain detects an edited event, a removed event and a
rewritten pruning anchor, and that legacy pre-chain rows are labelled instead of
reported as tampered. The API test checks filters, totals and the verify
contract. The Playwright test reads `/api/audit/verify`, opens the Audit page,
asserts the verified state, narrows the list with a filter and opens an event.

Limits are deliberate: the M3 chain alone is not signed, so write access to the
local SQLite file could rebuild it, and truncating only the newest events is
detectable only by comparing `chain_head` with an external export. Retention is
the newest 500 rows; a startup anchor preserves continuity across pruning.

## Milestone 4-A verification (2026-12-04)

Milestone 4-A signs each new audit event with a local Ed25519 key and adds
offline bundle verification. The chain, retention and legacy labelling from M3
are unchanged.

| Run | Command | Result |
|---|---|---|
| Backend unit and API suite | `python -m pytest -q` in `apps/studio/backend` | 78 passed |
| Frontend production build | `npm run build` | `tsc` and Vite build succeeded |
| Audit browser checks | `npx playwright test -g "audit"` | 2 passed; chain, key, bundle download and event signature |
| Full browser suite | `npm run test:e2e` | 16 passed in 1.2 m |
| Read-only preflight | `scripts/doctor.ps1` | 13 PASS · 0 WARN · 0 FAIL |
| Live verification | `GET /api/audit/verify` | `valid=true`, chain and signatures valid, legacy rows labelled |
| Live key endpoint | `GET /api/audit/key` | Ed25519 public key and fingerprint returned; no private key |
| Offline bundle | `GET /api/audit/export` + `tools/verify_audit_bundle.py` | Bundle verified offline (`valid=true`, `signatures_valid=true`) |

`test_audit.py` proves a signed round trip, a tampered hash, a tampered
signature, a stripped signature or policy, a replaced key file, key loss and
offline bundle verification. Legacy rows without a hash stay `legacy`; rows
inserted after `signed_from` must be signed, and signatures without a complete
signing policy fail closed. The API tests cover the extended verify contract and
the key/export endpoints. Playwright checks the key and bundle endpoints, the
signing-key card, bundle download and the event signature detail.

Limits are deliberate: the private key lives beside the SQLite file, so an
operator with both can rebuild the chain and re-sign it. Deleted newest events
are still detectable only by comparing `chain_head` with an external copy. If
the key file is lost, existing signatures remain verifiable from the stored
public key but new events are unsigned and verification flags the gap.

## Milestone 5 verification (2026-12-04, scheduler hardened 2026-12-05)

Milestone 5 adds persisted named schedules, run-now, skip-next, overlap
protection, catch-up policy, a cross-process scheduler lock and guarded dump
retention. Scheduling reuses the existing verified backup job; retention only
removes `.dmp` files (plus their sidecar and matching log) whose SHA-256
sidecar still verifies. The original single interval row migrated to a
`backup_schedules` table as a schedule named `default`.

| Run | Command | Result |
|---|---|---|
| Backend unit and API suite | `python -m pytest -q` in `apps/studio/backend` | 120 passed |
| Frontend production build | `npm run build` | `tsc` and Vite build succeeded |
| Schedule/retention browser check | `npx playwright test -g "backup schedules"` | 1 passed; enable/pause, preview dialog, no dump mutation |
| Full browser suite | `npm run test:e2e` | 17 passed in 1.5 m |
| Live manual schedule run | `POST /api/backups/schedules/{id}/run` | Job succeeded, produced `oracledock_demo_20261204T160055Z.dmp` (700,416 bytes) with checksum |
| Live schedule reconciliation | `GET /api/backups/schedules` | `last_status=succeeded`, `last_finished_at` set, `next_run_at` advanced, scheduler running, lock free |
| Live retention preview | `POST /api/backups/retention/preview` | keep 5, 7 verified dumps, 2 delete candidates (1.25 MB), 0 protected |
| Live audit verification | `GET /api/audit/verify` | `valid=true`, `chain_valid=true`, `signatures_valid=true`, 30 checked / 28 signed / 2 legacy |
| Read-only preflight | `scripts/doctor.ps1` | 12 PASS · 1 WARN · 0 FAIL (disk headroom 2.45 GB, below the 10 GB guard) |
| Scheduled Task lifecycle | `scripts/schedule-task.ps1 -Action Register/Status/Unregister` | Registered `OracleDockStudio-Console` (AtLogOn, interactive, hidden `studio.ps1 -NoBuild`, 3 restarts); Status reported Ready; task left registered for the operator |

`test_backup_schedule.py` covers schedule persistence and validation for all
three rule kinds (interval, daily, weekly), next-occurrence computation,
catch-up `run`/`skip` policies, skip-next, restart adoption of an in-flight
scheduled job by a fresh scheduler, auto-prune after a manual run-now,
cross-process lock exclusivity — including a test that spawns a real second
OS process against the same SQLite file — a second due schedule waiting while
busy, the disk guard blocking submission below the free-space floor with a
single deduplicated audit event and recovery on the next tick, verified-only
deletion, refusal to delete the last verified dump,
checksum-mismatch protection, scheduler firing and next-run advance,
reconciliation after a failed backup, verified auto-prune and run-now
overlap/cadence behaviour, `history_keep` pruning of restore logs/manifests
and finished job rows (never queued or running), the same bound flowing
through preview, `PRUNE` apply and auto-prune, and the `.trash/` quarantine —
files move to a timestamped trash folder, entries older than the TTL are
purged on the next apply, and `ORACLEDOCK_BACKUP_TRASH=0` restores permanent
deletion. API tests cover schedule CRUD,
duplicate-name 409, run-now-while-busy and retention-apply-while-busy 409s,
unknown-id 404, range validation, preview and confirmed `PRUNE` apply. The browser test enables and
pauses a schedule and opens the read-only preview without applying it; a live
read-only history preview against the real archive confirmed the migration
and delete counts, but destructive apply was deliberately not executed so the
archive evidence stays intact. `test_notify.py` covers the optional job
webhook: payload shape on terminal status, disabled-by-default behaviour,
non-http scheme rejection, and audited (never job-fatal) delivery failure.
`test_backup_schedule.py` also covers dump replication: a verified dump and
its sidecar are copied to `ORACLEDOCK_BACKUP_COPY_DIR` with the copy
re-hashed, an unverified source is refused, and the feature is a no-op when
the variable is unset.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `DEMO_SCHEMA_PASSWORD` | none (required) | Password for `ORACLEDOCK_DEMO` |
| `ORACLE_HOST` | `127.0.0.1` | Test client host |
| `ORACLE_PORT` | `1521` | Test client port |
| `ORACLE_SERVICE` | `FREEPDB1` | Service name |
| `DEMO_SCHEMA` | `ORACLEDOCK_DEMO` | Schema/user under test |
| `ORACLEDOCK_TEST_TIMEOUT` | `1200` | Health-wait ceiling in seconds |
| `ORACLEDOCK_RUN_PERSISTENCE` | `0` | Enable recreate test |
| `ORACLEDOCK_RUN_BACKUP_TESTS` | `0` | Enable backup/restore test |
| `MONITOR_SCHEMA_PASSWORD` | empty | Enables the `ORACLEDOCK_MONITOR` user + observability Oracle metrics |
| `ORACLEDOCK_MONITOR` | `1` | Set `0` to disable the monitoring collector |

## Observability tests

`tests/test_monitoring.py` (20 tests, Oracle fully mocked) covers settings
get/patch, snapshot/sample round-trips, alert open/dedupe/acknowledge/
resolve/reopen lifecycle, threshold rules, missing-metric suppression,
connection-error classification, Oracle's upper-case column-name
normalisation, autoextend-aware tablespace risk, collector module isolation,
stale handling and API response shape including a no-secrets check.
`e2e/observability.spec.ts` checks the page renders with live *or* degraded
data — it passes with the engine stopped because unavailable states are
first-class.

Live Oracle-side verification passes once `MONITOR_SCHEMA_PASSWORD` is set in
`.env` and the container has provisioned `ORACLEDOCK_MONITOR`. The monitoring
user receives only `SELECT` on the fixed `V_$` views and the DBA_* capacity
views (Oracle rejects grants on the `V$` synonyms with ORA-02030), the
collector reports `HEALTHY`, and tablespace risk is evaluated against each
datafile's autoextend ceiling so preallocated SYSTEM/SYSAUX datafiles do not
raise false CRITICAL alerts.

## What the persistence test does (and does not do)

1. inspects mounts and proves `/opt/oracle/oradata` is a **volume**, not a bind;
2. inserts `persistence-<uuid>` into `PERSISTENCE_LOG` and commits;
3. runs `docker compose up -d --force-recreate`;
4. waits for `healthy` (default 20 min);
5. asserts the container ID changed;
6. asserts the volume still exists;
7. reconnects and asserts the marker is present exactly once.

It never runs `docker compose down -v`, `docker volume rm` or any prune. The
marker rows are deliberately left in place as evidence; the unique constraint
prevents duplicates across runs.

## Exit codes (scripts)

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | Docker CLI/engine prerequisite failed |
| 2 | configuration problem (`.env`, compose, venv) |
| 3 | container unhealthy, missing, or port conflict |
| 4 | test suite failed |
| 5 | operational failure (start, backup, restore, init) |

## Evidence for the report

Capture, in order:

```powershell
New-Item -ItemType Directory -Force docs\evidence | Out-Null
.\scripts\status.ps1 | Out-File docs\evidence\status.txt -Encoding utf8
.\scripts\test.ps1 -IncludePersistence -IncludeBackupRestore | Tee-Object docs\evidence\tests.txt
$c = (docker inspect oracledock-oracle | ConvertFrom-Json)[0]
[pscustomobject]@{
    Id = $c.Id; Name = $c.Name; Image = $c.Config.Image
    State = $c.State; Mounts = $c.Mounts; Healthcheck = $c.Config.Healthcheck
} | ConvertTo-Json -Depth 8 | Out-File docs\evidence\inspect.json -Encoding utf8
docker volume inspect oracledock_oracle_data | Out-File docs\evidence\volume.json -Encoding utf8
Get-FileHash .\backups\*.dmp -Algorithm SHA256 | Out-File docs\evidence\checksums.txt -Encoding utf8

# With the console running; both scripts write their own evidence files
.\scripts\e2e.ps1
.\scripts\doctor.ps1
```

> **Never** write the full `docker inspect` output to a file or issue: the
> `Config.Env` array contains `ORACLE_PWD` and `DEMO_SCHEMA_PASSWORD` in clear
> text. The redacted projection above deliberately omits it.

Recommended screenshots: Docker Desktop container healthy, `status.ps1` output,
test summary, `PERSISTENCE_LOG` rows before/after recreation.

## Continuous integration

`.github/workflows/validate.yml` runs only static validation (no Oracle image,
no Docker state):

| Job | Checks |
|---|---|
| `compose` | `docker compose config --quiet`, YAML parse |
| `python` | `compileall`, helper import, requirement files |
| `powershell` | parser errors for every `.ps1` on `windows-latest` |
| `shell` | `shellcheck -S error` on container scripts |
| `console` | backend pytest, frontend build, `npx playwright test --list` |
| `hygiene` | no tracked `.env`/`.dmp`, no real passwords, LF endings, ADR index, browser-guard checks, required files |

Runtime tests and browser assertions are executed locally against the live
platform; CI cannot afford a 13.8 GB image pull, a 15-minute database creation
or a running console.

## Adding tests

- Put database helpers in `tests/db_helpers.py`; keep suites independent.
- Gate state-changing suites behind an `ORACLEDOCK_*` flag and document them
  here and in the README table.
- Never hard-code credentials or schema names; use `db_helpers` constants.
- Assert on catalog views the demo user can actually read (`USER_*`).
