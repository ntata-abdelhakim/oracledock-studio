# OracleDock Studio Console

The console is a local operator surface for the OracleDock Studio platform. It
turns the audited PowerShell/Docker workflow into a browser application while
keeping every platform guarantee: the named volume is preserved, SQL is
read-only, secrets stay in `.env`, and the legacy containers are only inspected.

![Platform overview](screenshots/overview.png)

---

## 1. What it provides

| Area | Capability |
|---|---|
| Overview | Container health, endpoint, image digest, volume, schema size, disk, acceptance status, activity |
| Schema explorer | Tables, columns, constraints, indexes, CSV export |
| Data browser | Paged, sortable rows, CSV export, read-only guards |
| SQL workbench | CodeMirror editor, `Ctrl+Enter`, SELECT-only guard, row cap, query history |
| Operations | Start, stop, restart, force-recreate; typed confirmation tokens; live job console; audit trail |
| Audit trail | Hash-chained, Ed25519-signed event history; chain verification, filters, signed bundle export |
| Backups & restore | Dump inventory with re-verified SHA-256, download, non-destructive per-table restore proof, verification logs, named schedules and safe dump retention |
| Test center | Six live acceptance checks, safe suite, full 19-test gate, recent runs |
| Logs | Container log tail and newest restore transcript, auto-refresh, download |
| Settings | Connection tester, redacted runtime environment, paths, safety guarantees, theme |

Every page was exercised against the live database; screenshots for the original
pages are stored in [`docs/screenshots/`](screenshots/). The newer Audit page is
covered by the Playwright suite instead.

---

## 2. Architecture

```mermaid
flowchart LR
    B["Browser<br/>127.0.0.1:8090"] -->|"/api/*"| F["FastAPI<br/>Python 3.13 venv"]
    F --> P["python-oracledb<br/>connection pool"]
    P --> O[("Oracle 26ai Free<br/>oracledock-oracle")]
    F --> S[("SQLite<br/>jobs · audit · history")]
    F -->|"subprocess"| W["PowerShell wrappers<br/>scripts/*.ps1"]
    W --> D["Docker Engine"]
    D --> O
    F --> E["Evidence + backups<br/>docs/evidence · backups/"]
```

The SPA is built by Vite into `apps/studio/frontend/dist/` and served by
FastAPI. In development, Vite proxies `/api` to the backend.

```mermaid
sequenceDiagram
    participant U as Operator
    participant A as React SPA
    participant B as FastAPI
    participant J as Job manager
    participant P as PowerShell wrapper
    participant D as Docker / Oracle
    U->>A: Confirm "RESTORE"
    A->>B: POST /api/backups/restore {dump, confirm}
    B->>B: verify token + validate dump name
    B->>J: enqueue job
    J-->>B: job id
    B-->>A: 202 {job}
    loop every 1.5 s
        A->>B: GET /api/jobs/{id}
        B-->>A: status + streamed output
    end
    J->>P: restore.ps1 -Dump ...
    P->>D: Data Pump import into restore schema
    D-->>P: row/table verification
    P-->>J: exit code + output
    J-->>A: succeeded / failed + verification evidence
```

Jobs run sequentially through one worker. A running job can be cancelled from
the console (`taskkill /T /F` on the PowerShell tree), and every transition is
recorded in the audit table.

---

## 3. Safety model

- **Loopback only** — the server binds `127.0.0.1:8090`; there is no
  authentication because the surface is not network-exposed. Do not bind it to
  a LAN interface.
- **No Docker socket in the browser** — operations call the audited wrappers in
  `scripts/`; arbitrary Docker commands cannot be submitted.
- **No destructive primitives** — the console exposes no `prune`, `down -v`, or
  volume removal. Recreate uses `--force-recreate` and keeps
  `oracledock_oracle_data`.
- **Typed tokens** — stop/restart/recreate/full-gate/restore/retention require
  `STOP`, `RESTART`, `RECREATE`, `FULL`, `RESTORE`, `PRUNE` respectively. Tokens
  are validated server-side.
- **Bounded backup retention** — named schedules in `backup_schedules` carry
  `kind` (`interval` 1–168 h, `daily` at a UTC time, `weekly` on chosen
  weekdays), `enabled`, `retention_keep` (1–50), `auto_prune` and `catch_up`
  (`run`/`skip`) in SQLite. An optional `history_keep` (1–500) additionally
  bounds restore logs/manifests and finished job rows by count; audit events
  keep their own 500-row cap. A disk guard (`ORACLEDOCK_BACKUP_MIN_FREE_GB`,
  default 1 GB) refuses every backup submission — manual, run-now or
  scheduled — when the backups volume is nearly full, and the schedules
  endpoint reports current free space. Retention removals are quarantined:
  files move to `.trash/` inside the backups directory and are purged only
  after `ORACLEDOCK_BACKUP_TRASH_DAYS` (default 7); `ORACLEDOCK_BACKUP_TRASH=0`
  restores permanent deletion.
  Retention deletes only dump files whose `.sha256` sidecar still verifies, only
  inside the configured backups folder, and never the newest verified dump or an
  unverified/read-only/unreadable one. It recomputes the plan immediately before
  applying, removes only the matching dump + sidecar + `.log` (plus
  `restore_*` history artifacts and finished job rows when `history_keep` is
  set), and is blocked
  while a backup or restore job is queued or running. Oracle, the container and
  the named volume are never touched by scheduling or retention.
- **Job notifications** — `ORACLEDOCK_NOTIFY_WEBHOOK` (http/https URL, unset
  by default) receives a minimal JSON event (`job.finished` with job id, kind,
  status, summary, duration) whenever any job reaches a terminal state.
  Delivery is best-effort on a daemon thread with a 5-second timeout; failures
  are audit-logged as `notify.failed` and never fail the job.
- **Off-site dump copies** — `ORACLEDOCK_BACKUP_COPY_DIR` (unset by default)
  names a second directory such as a NAS share. After each successful backup,
  the verified `.dmp` and `.sha256` are copied there and the copy is re-hashed;
  failures are audit-logged as `backup.replicate` without failing the job. The
  target is outside the backups directory, so retention never prunes it.
- **Database observability** — a read-only monitoring layer
  (`app/monitoring/`) samples Oracle through a dedicated least-privilege
  `ORACLEDOCK_MONITOR` user (provisioned only when
  `MONITOR_SCHEMA_PASSWORD` is set) plus container stats via read-only
  `docker stats`/`inspect`. A single collector thread stores bounded
  snapshots/samples in `studio.db`, evaluates deterministic threshold rules
  into deduplicated alerts with explainable diagnostics, and never executes,
  kills or modifies anything inside Oracle. See ADR-012. Tablespace alerts
  measure used space against the autoextend ceiling (`maxbytes`) when it is
  known, so preallocated SYSTEM/SYSAUX datafiles near 100% of their current
  allocation do not raise false CRITICAL alerts; the API exposes both
  `usage_pct` (allocation fill) and `risk_pct` (risk against the ceiling).
- **Read-only SQL** — `sqlglot` accepts exactly one `SELECT`/set operation,
  rejects row locks and `SELECT INTO`, and the connection additionally runs
  inside `SET TRANSACTION READ ONLY`.
- **Secrets** — the backend reads `.env`; the API returns only
  `password_configured`, and environment values are masked. Full
  `docker inspect` output is never rendered or written.
- **Legacy containers** — `oracle-db` and `funny_mccarthy` are shown from a
  read-only status projection and are never started, stopped, or removed.
- **Tamper-evident audit** — each audit row stores a SHA-256 hash over its
  fields and the previous row's hash, then signs that hash with a local Ed25519
  key. `/api/audit/verify` recomputes the chain and checks every signature,
  reporting the first broken event and distinguishing chain failures from
  signature failures. The trail keeps the newest 500 rows and writes a pruning
  anchor before discarding older ones. This detects edits, deletions and
  reordering of stored rows. It is not remote attestation: an operator with both
  the SQLite file and the private key could rebuild the chain, and truncating
  only the newest rows is detectable only by comparing `chain_head` with an
  external copy. `GET /api/audit/export` returns a signed bundle that
  `tools/verify_audit_bundle.py` verifies offline without the server.
- **Recorded rationale** — eleven [ADRs](decisions/README.md) and the
  [threat model](THREAT_MODEL.md) state why these boundaries exist and which
  risks remain.

---

## 4. Run it

Requirements: the platform dependencies from the main README, plus Node.js 20+
for building the frontend. The Python virtualenv lives at the repository root.

```powershell
# one-time
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r apps\studio\backend\requirements.txt
Push-Location apps\studio\frontend
npm install
npm run build
Pop-Location

# every launch
.\scripts\studio.ps1 -Open
```

`schedule-task.ps1 -Action Register` optionally registers a per-user Windows
Scheduled Task that relaunches the console hidden at logon so scheduled
backups survive closing the browser; it runs only while you are logged on.
`studio.ps1` checks backend imports, installs missing Python packages, rebuilds
the SPA when `src/` is newer than `dist/`, refuses an occupied port, and starts
Uvicorn. Parameters:

| Parameter | Effect |
|---|---|
| `-Port 8090` | Local TCP port (default 8090) |
| `-NoBuild` | Skip the frontend freshness check/build |
| `-Open` | Open the console in the default browser |

Manual launch:

```powershell
Push-Location apps\studio\backend
..\..\..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8090
Pop-Location
```

Frontend development with hot reload:

```powershell
# terminal 1
Push-Location apps\studio\backend
..\..\..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8090
Pop-Location

# terminal 2
Push-Location apps\studio\frontend
npm run dev        # http://127.0.0.1:5173, /api proxied to :8090
Pop-Location
```

---

## 5. Pages

| Page | Route | Highlights |
|---|---|---|
| Overview | `/` | Hero health, four KPIs, row-count chart, acceptance checklist, audit |
| Schema Explorer | `/schema` | Filterable tables, column types, constraints, indexes, CSV |
| Data Browser | `/data` | Server-side pagination and sorting, page-size control, CSV |
| SQL Workbench | `/sql` | PL/SQL dialect editor, history, capped results, error surface |
| Operations | `/operations` | Lifecycle actions, confirmation dialogs, live console, legacy view |
| Audit Trail | `/audit` | Chain and signature verification, signing-key fingerprint, action/status/time filters, event detail, signed bundle export |
| Backups & Restore | `/backups` | Dump table with checksum state, download, restore, per-table manifests, verification logs, named backup schedules (interval/daily/weekly) with run-now, skip-next and guarded retention preview/apply |
| Test Center | `/tests` | 6 acceptance checks, safe/full suites, recent runs |
| Logs | `/logs` | Container/restore tabs, tail size, pause, download |
| Observability | `/observability` | Database health, sessions, tablespaces, resources, invalid objects, long queries, alerts with explainable diagnostics, collection health |
| Settings | `/settings` | Connection test, redacted env, paths, safety rules, theme |

| | |
|---|---|
| ![SQL results](screenshots/workbench-results.png) | ![Test center](screenshots/tests.png) |
| ![Backups](screenshots/backups.png) | ![Light theme](screenshots/overview-light.png) |

A full gallery: `overview.png`, `schema.png`, `data-browser.png`,
`workbench.png`, `workbench-results.png`, `operations.png`, `backups.png`,
`tests.png`, `logs.png`, `settings.png`, `settings-connection.png`,
`overview-light.png`.

---

## 6. API surface

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/healthz` | Liveness |
| GET | `/api/status` | Container, database, volume, legacy, disk, endpoint |
| GET | `/api/audit?limit=&offset=&action=&status=&since=` | Paged audit events with filters and facets |
| GET | `/api/audit/verify` | Recompute the audit hash chain and check Ed25519 signatures |
| GET | `/api/audit/key` | Public audit key, fingerprint and signing status (never the private key) |
| GET | `/api/audit/export` | Signed audit bundle with public key and pruning anchor for offline verification |
| GET | `/api/acceptance` | Six acceptance checks + evidence summary |
| GET | `/api/schema/tables` | Catalog tables |
| GET | `/api/schema/tables/{table}` | Columns, constraints, indexes |
| GET | `/api/data/{table}` | Paged/sorted rows |
| GET | `/api/data/{table}/export` | CSV stream |
| POST | `/api/sql` | Guarded SELECT (`max_rows` 1–1000) |
| GET | `/api/sql/history?limit=` | Recent queries |
| POST | `/api/ops/{action}` | start, stop, restart, recreate |
| GET | `/api/jobs?limit=` | Job list |
| GET | `/api/jobs/{id}` | Job status/output |
| POST | `/api/jobs/{id}/cancel` | Cancel running job |
| POST | `/api/tests/run` | Safe suite or full gate |
| GET | `/api/backups` | Dumps + restore logs |
| POST | `/api/backups/run` | Data Pump export |
| POST | `/api/backups/restore` | Restore dump |
| GET | `/api/backups/schedules` | Named schedules + scheduler worker state + disk guard (`free_gb`/`min_free_gb`) |
| POST | `/api/backups/schedules` | Create schedule (interval/daily/weekly rule) |
| PUT | `/api/backups/schedules/{id}` | Update rule, retention, catch-up |
| DELETE | `/api/backups/schedules/{id}` | Delete schedule |
| POST | `/api/backups/schedules/{id}/run` | Queue the scheduled backup path immediately |
| POST | `/api/backups/schedules/{id}/skip` | Skip the next occurrence |
| POST | `/api/backups/retention/preview` | Read-only retention plan (`.dmp` + history delete/protected lists) |
| POST | `/api/backups/retention/apply` | Apply retention after typed `PRUNE` confirmation |
| GET | `/api/backups/logs?name=` | Restore transcript tail |
| GET | `/api/backups/{name}/download` | Dump download |
| GET | `/api/logs?source=&tail=` | Container or restore logs |
| GET | `/api/settings` | Redacted configuration |
| POST | `/api/settings/test-connection` | Live connection probe |
| GET | `/api/monitoring/overview` | Aggregated health/sessions/tablespace/resource/alert summary |
| GET | `/api/monitoring/health` | Instance status, open mode, role, startup time |
| GET | `/api/monitoring/uptime` | Oracle instance vs container uptime |
| GET | `/api/monitoring/sessions` | Session counts + filterable/sortable rows from latest snapshot |
| GET | `/api/monitoring/sessions/{sid}` | Single session detail (`?serial=`) |
| GET | `/api/monitoring/tablespaces` | Permanent + temporary usage with thresholds |
| GET | `/api/monitoring/resources` | Oracle CPU/SGA/PGA + container CPU/memory |
| GET | `/api/monitoring/invalid-objects` | Invalid objects with owner/type/name filters |
| GET | `/api/monitoring/long-queries` | Active sessions over the long-call threshold |
| GET | `/api/monitoring/connections` | Connection check stats, events, classifications |
| GET | `/api/monitoring/alerts` | Alert list with state/severity filters + diagnostics |
| GET | `/api/monitoring/alerts/{id}` | Alert detail, lifecycle events, diagnostics |
| POST | `/api/monitoring/alerts/{id}/acknowledge` | Acknowledge an open alert (no DB change) |
| GET | `/api/monitoring/history?module=&metric=&since=` | Stored samples for charts |
| GET | `/api/monitoring/collection-status` | Collector state, per-module status, connection stats |
| GET/PATCH | `/api/monitoring/settings` | Intervals, thresholds, retention (PATCH audited) |

---

## 7. Backend layout

```
apps/studio/backend/
├── app/
│   ├── main.py          # lifespan, routers, SPA fallback
│   ├── config.py        # .env loading, paths, endpoint settings
│   ├── db.py            # pool, read-only connection, row serialization
│   ├── store.py         # SQLite jobs, hash-chained audit, query history
│   ├── sql_guard.py     # sqlglot SELECT-only validation
│   ├── sql_service.py   # guarded execution + READ ONLY transaction
│   ├── catalog.py       # tables, detail, paging, CSV
│   ├── metrics.py       # database metrics (cached)
│   ├── docker_state.py  # read-only Docker queries + log tails
│   ├── service.py       # status aggregation (cached)
│   ├── jobs.py          # queue, worker, cancellation, wrapper invocation
│   ├── scheduler.py     # multi-schedule rule engine, cross-process lock, verified auto-prune
│   ├── monitoring/      # observability center: oracle queries, collector, anomaly engine, history
│   ├── backups.py       # dump inventory, restore logs, validation, retention
│   ├── evidence.py      # acceptance checks from docs/evidence
│   └── routers/         # status, schema, jobs, settings
├── tests/               # pytest: sql guard, audit chain + API smoke
├── requirements.txt
└── pytest.ini
```

State lives in `apps/studio/backend/data/studio.db` (git-ignored). Jobs are kept
across restarts for audit; a job interrupted by a server shutdown is marked
`interrupted`.

---

## 8. Verification

```powershell
# backend unit + API smoke tests
Push-Location apps\studio\backend
..\..\..\.venv\Scripts\python.exe -m pytest -q
Pop-Location

# type-safe production build
Push-Location apps\studio\frontend
npm run build
Pop-Location
```

Latest local result: **78 passed** (SQL guard, audit chain/signature and API contract tests)
and a clean `tsc && vite build`. The Playwright suite then exercised the console
against the live container without running a lifecycle, backup or restore action.

With the console running, two more checks capture browser and host evidence:

```powershell
.\scripts\e2e.ps1       # Playwright against the live console
.\scripts\doctor.ps1    # read-only preflight and safety checks
```

The browser suite uses installed Chrome and asserts 16 live behaviours: status,
theme, `Ctrl K`, schema, data, sample SQL, `DELETE` rejection, the operations
token guard, backup checksums, per-table restore proof, audit chain verification,
signed bundle export and event signatures, the connection probe and mobile
layout. It performs no lifecycle, backup or restore action. Latest local run:
**16 passed**. The preflight is read-only and reports **13 PASS · 0 WARN ·
0 FAIL** on the same host. Evidence files under
`docs/evidence/` are regenerated by `scripts/e2e.ps1` and `scripts/doctor.ps1`;
they are not edited by hand.

The console does not replace the platform gate in
[`docs/TESTING.md`](TESTING.md). The full gate remains the 19-test,
~16-minute runtime proof invoked from the Test Center with the `FULL` token.

---

## 9. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Frontend build missing` | Run `npm run build` or launch without `-NoBuild` |
| Port already in use | Stop the other process or use `-Port` |
| `database unavailable` in every panel | Check `docker compose ps`; start via Operations |
| Workbench returns `ORA-...` | The SQL is syntactically valid but Oracle rejected it; read the message |
| Status card shows `not connected` during startup | The pool is opening; refresh after a few seconds |
| Restore/full gate dialog rejects the token | Tokens are case-sensitive: `RESTORE`, `FULL` |
| First status request is slow | Docker CLI latency on this host; results are cached 20 s |
