# OracleDock Studio

A reproducible, single-node **Oracle AI Database 26ai Free** platform on Docker
Desktop for Windows. One `compose.yaml`, a pinned image digest, a named data
volume, automated schema initialization, a real health probe, a Python test
suite, logical backup/restore, and operator scripts.

> **Project status: platform gates complete + Studio Console delivered.**
> The platform runs on the audited Windows 11 + Docker Desktop host and the
> full local suite passes against the live database: connection and schema
> tests, a volume-survives-`--force-recreate` proof, and a Data Pump
> export/import round trip into a separate schema. The local web console adds
> live monitoring, schema/data browsing, a guarded SQL workbench, lifecycle
> operations, backup/restore, acceptance checks and log tails. A 17-check
> Playwright suite, a read-only `doctor.ps1` preflight, eleven ADRs and a threat
> model are included. See
> [docs/TESTING.md](docs/TESTING.md#runtime-results-2026-11-16),
> [docs/APP.md](docs/APP.md) and [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

---

## What this project delivers

| Concern | Implementation |
|---|---|
| Database | Oracle AI Database 26ai Free 23.26.3.0.0, `linux/amd64`, pinned by digest |
| Orchestration | Docker Compose v2, project name `oracledock-studio` |
| Persistence | Named volume `oracledock_oracle_data` mounted at `/opt/oracle/oradata` |
| Network | Private bridge `oracledock_net`; SQL*Net published on `127.0.0.1:1521` only |
| Initialization | `database/init/00_bootstrap.sh` + five idempotent SQL modules |
| Health | CDB/PDB `READ WRITE` + SQL probe + listener service registration |
| Tests | `unittest` + `python-oracledb` thin mode (no Oracle Client) |
| Backup | Data Pump schema export with checksum, written to `./backups` |
| Restore | Non-destructive import into `ORACLEDOCK_DEMO_RESTORE` |
| Operator UX | PowerShell 5.1 scripts with preflight checks and meaningful exit codes |
| Console | React + FastAPI local UI on `127.0.0.1:8090`: monitoring, schema/data browser, SELECT-only workbench, operations, backups, acceptance tests, logs |
| Browser proof | 17 Playwright checks against the live console; no lifecycle, backup or restore action executed |
| Preflight | Read-only `scripts/doctor.ps1` with PASS/WARN/FAIL evidence and no destructive suggestions |
| Decisions | Eleven ADRs and a one-page threat model in `docs/` |

## Repository layout

```
oracledock-studio/
├── compose.yaml                     # the entire deployment
├── .env.example                     # template; copy to .env
├── requirements-dev.txt             # host-side test dependencies
├── Makefile                         # convenience targets (WSL/Git Bash)
├── backups/                         # Data Pump output (git-ignored)
├── config/oracle/healthcheck.sh     # container readiness probe
├── database/
│   ├── init/
│   │   ├── 00_bootstrap.sh          # schema bootstrap (sourced on every start)
│   │   └── sql/01..05*.sql          # tablespace, DDL, data, indexes, verification
│   └── scripts/                     # backup.sh, restore.sh, healthcheck.sh
├── apps/studio/                     # local console (FastAPI + React)
│   ├── backend/                     # API, jobs, SQL guard, catalog, evidence
│   └── frontend/                    # Vite + React SPA and Playwright suite
├── scripts/                         # operator entry points, doctor.ps1, e2e.ps1
├── tests/                           # python-oracledb test suite
├── docs/                            # documentation, ADRs, threat model, evidence
└── .github/workflows/validate.yml   # static CI validation (no Oracle needed)
```

## Prerequisites

- Windows 11 with Docker Desktop (WSL2 backend) and **at least 15-20 GB free**
  on the drive hosting `docker_data.vhdx`
- Docker Engine 24+ / Compose v2
- Python 3.9+ on the host (only for tests)
- Node.js 20+ for the console frontend build
- The Oracle Free image pulled once (about 13.8 GB on disk)

## Quick start

```powershell
Copy-Item .env.example .env
notepad .env                       # replace every __CHANGE_ME_*__ value

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

.\scripts\start.ps1                # compose up + wait for healthy
.\scripts\test.ps1                 # non-destructive test suite

# optional local web console
.\.venv\Scripts\python.exe -m pip install -r apps\studio\backend\requirements.txt
Push-Location apps\studio\frontend; npm install; npm run build; Pop-Location
.\scripts\studio.ps1 -Open         # http://127.0.0.1:8090
.\scripts\schedule-task.ps1 -Action Register   # optional: console+scheduler at logon
.\scripts\doctor.ps1               # read-only preflight
.\scripts\e2e.ps1                  # 11 browser checks (console must be running)
```

Connection details (credentials come from `.env`, never from this file):

| Item | Value |
|---|---|
| Host / port | `127.0.0.1:1521` |
| Service name | `FREEPDB1` |
| Pluggable database | `FREEPDB1` |
| Demonstration schema | `ORACLEDOCK_DEMO` |
| Administrative user | `system` (SQL*Plus: `sys` with SYSDBA) |

## What initialization does

The pinned image ships a prebuilt database, so the container always adopts an
existing database and the image's first-creation hook never fires. The
bootstrap is therefore mounted at `/opt/oracle/scripts/startup/00_bootstrap.sh`,
which the image sources on **every** container start. That script:

1. validates the demo password policy (12-30 chars, mixed case + digit, safe charset);
2. waits until the instance accepts SYSDBA connections and `FREEPDB1` is `READ WRITE`;
3. creates (or updates) `ORACLEDOCK_DEMO` in `FREEPDB1` with least-privilege grants;
4. applies `01_create_schema.sql` ... `05_verification.sql` in order, but only
   when the schema is not yet initialized;
5. aborts container startup if any step fails.

Every module is idempotent: `.\scripts\init.ps1` re-applies the whole chain to
a running database (it sets `FORCE_INIT=1`) without duplicating data.

## Testing

| Suite | Default | Changes container state? |
|---|---|---|
| `test_database_connection.py` | runs | no |
| `test_initialization.py` | runs | no |
| `test_persistence.py` | opt-in (`-IncludePersistence`) | yes: `--force-recreate` |
| `test_backup_restore.py` | opt-in (`-IncludeBackupRestore`) | yes: writes dump, adds schema |

```powershell
.\scripts\test.ps1
.\scripts\test.ps1 -IncludePersistence
.\scripts\test.ps1 -IncludePersistence -IncludeBackupRestore
```

Console checks (no database changes):

```powershell
Push-Location apps\studio\backend
..\..\..\.venv\Scripts\python.exe -m pytest -q   # 120 passed
Pop-Location
Push-Location apps\studio\frontend
npm run build                                    # tsc + vite production build
Pop-Location

.\scripts\doctor.ps1                             # read-only host preflight
.\scripts\e2e.ps1                                # 17 Playwright checks; console must be running
```

Latest evidence: **120 backend tests**, **17/17 browser checks**, and
preflight **12 PASS · 1 WARN · 0 FAIL**. The browser suite does not start, stop,
back up or restore anything.

## Persistence demonstration

The graded persistence scenario is automated:

1. insert a unique marker into `PERSISTENCE_LOG`;
2. `docker compose up -d --force-recreate` (container replaced, same volume);
3. wait for health;
4. prove the marker is still present.

The volume is **never** deleted by any script in this repository.

## Backup and restore

```powershell
.\scripts\backup.ps1                 # Data Pump export -> .\backups\*.dmp + .sha256
.\scripts\restore.ps1                # newest dump -> ORACLEDOCK_DEMO_RESTORE
.\scripts\restore.ps1 -ReplaceLiveSchema   # destructive, typed confirmation
```

## Documentation

| Document | Contents |
|---|---|
| [docs/ENVIRONMENT_AUDIT.md](docs/ENVIRONMENT_AUDIT.md) | Measured host/engine/image facts, legacy containers, risks |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Design, diagrams, init/health/test flows, gates |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Prerequisites, first boot, verification, uninstall |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | Every environment variable, mount and tuning knob |
| [docs/DATABASE.md](docs/DATABASE.md) | Schema, ERD, constraints, seed data, SQL conventions |
| [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) | Backup/restore design, artifacts, limitations |
| [docs/TESTING.md](docs/TESTING.md) | Test matrix, environment flags, evidence collection |
| [docs/APP.md](docs/APP.md) | Studio Console: architecture, pages, safety model, API, runbook |
| [docs/decisions/](docs/decisions/README.md) | Five accepted architecture decision records |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | Trust boundaries, threats, controls, residual risks |
| [docs/evidence/](docs/evidence/) | Captured status, tests, browser checks and preflight output |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Exit 137, OOM, ports, init failures, disk |

## Safety rules honoured by this repository

- Never `docker system prune`, `docker volume prune`, `docker compose down -v`.
- The named volume is the single source of truth; `stop.ps1 -Remove` keeps it.
- Only one Oracle instance runs at a time on this 3.75 GiB host.
- The two pre-existing containers (`oracle-db`, `funny_mccarthy`) are inspected
  read-only and never modified.
- The image digest is pinned; no floating tags.
- Credentials live in `.env` (git-ignored) and are never printed by scripts.

## Known limitations

- Runtime evidence is from one Windows 11 host with a 3.75 GiB Docker VM; it is
  a correctness record, not a performance or high-availability claim.
- Single instance, no Data Guard, no RAC, no archivelog mode (v1).
- Thin-mode tests cannot connect `AS SYSDBA`; administrative verification runs
  inside the container with SQL*Plus.
- Legacy database contents are dormant in stopped containers' writable layers
  and are not migrated.

## License

Academic coursework. The Oracle image is distributed under the Oracle Free
license; accept its terms on first pull. No source license file is included.
