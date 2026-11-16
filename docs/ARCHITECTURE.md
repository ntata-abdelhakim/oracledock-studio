# Architecture — OracleDock Studio

**Project:** Design and Deployment of a Containerized Oracle Database Platform Using Docker  
**Document status:** Proposed architecture for approval (Phase 2 design artifact)  
**Companion document:** [`docs/ENVIRONMENT_AUDIT.md`](ENVIRONMENT_AUDIT.md)

---

## 1. Design Goals

1. A reproducible, single-node Oracle Database platform on Docker Desktop for Windows.
2. Persistent data that survives container recreation, demonstrated by an automated test.
3. Automated, idempotent SQL initialization of a realistic demo schema.
4. Readiness-based health checking (instance + PDB + listener + SQL), not just "container is running".
5. Credentials isolated from Git; no secrets in images, logs, or documentation.
6. Safe operation: no destructive Docker commands, no interference with existing Docker resources.
7. Documentation and tests that a marker can reproduce on another Windows 11 + Docker Desktop machine.

## 2. Non-Goals

- High availability, RAC, Data Guard, or Kubernetes.
- A production-grade web application or admin dashboard.
- Physical/block-level backup as the primary workflow (logical Data Pump backup is the academic deliverable; RMAN is documented as an extension).
- Tuning Oracle beyond what the 3.75 GiB Docker VM can support.
- Migrating or modifying the two legacy Oracle containers.

## 3. Architecture Overview

```mermaid
flowchart TB
  subgraph HOST["Windows 11 host (only C:, limited free space)"]
    subgraph TOOLS["Operator tooling (host)"]
      PS["PowerShell 5.1 scripts<br/>start / stop / status / logs / test / backup"]
      PY["Python 3.11 tests<br/>python-oracledb (thin mode)"]
      MAKE["Optional Makefile<br/>convenience only"]
    end
    subgraph VM["Docker Desktop 4.52 WSL2 VM - 8 vCPU / 3.75 GiB RAM"]
      subgraph NET["oracledock_net (bridge)"]
        subgraph CONT["container: oracledock-oracle"]
          ORA["Oracle Database 26ai Free<br/>SID FREE / PDB FREEPDB1<br/>listener 1521"]
          HC["healthcheck.sh<br/>instance + PDB + listener + SQL"]
          INIT["/opt/oracle/scripts/startup (ro)<br/>00_bootstrap.sh"]
          SQL["/opt/oracle/initdb (ro)<br/>sql/01..05"]
          DBS["/opt/oracle/scripts/db (ro)<br/>backup / restore / healthcheck"]
        end
        VOL[("named volume<br/>oracledock_oracle_data<br/>/opt/oracle/oradata")]
        BKP[/"bind mount<br/>./backups -> /opt/oracle/backups"/]
      end
    end
  end
  PS --> VM
  MAKE -.-> PS
  PY -- "127.0.0.1:1521 / FREEPDB1" --> ORA
  CONT --- VOL
  HC -. "probe every 30 s" .-> ORA
  INIT -. "first DB creation only" .-> ORA
  INIT --> SQL
  ORA -- "Data Pump dumps" --> BKP
  DBS -. "operator commands" .-> ORA
```

### 3.1 Component responsibilities

| Component | Responsibility |
|---|---|
| `oracledock-oracle` container | Runs the official Oracle 26ai Free image as user `oracle` (UID 54321) |
| Named volume `oracledock_oracle_data` | Holds `/opt/oracle/oradata` (control files, datafiles, redo, archive logs) |
| `/opt/oracle/scripts/startup/00_bootstrap.sh` (read-only, single file) | Runs on every start; synchronises the demo user and initializes the schema once |
| `/opt/oracle/initdb` (read-only) | Ordered SQL modules 01-05, applied only by the bootstrap |
| `/opt/oracle/scripts/db` (read-only) | Container-side backup, restore and health helpers |
| `config/oracle/healthcheck.sh` | Readiness probe: database open, `FREEPDB1` open read-write, listener up, `SELECT 1 FROM dual` |
| `oracledock_net` | Dedicated bridge network; no dependency on existing Docker networks |
| `./backups` (bind mount, gitignored) | Destination for Data Pump dumps and logs |
| PowerShell scripts | Operator entry points with preflight checks and exit codes |
| Python test suite | Connection, initialization, and persistence verification |
| GitHub Actions | Static validation only (no Docker daemon, no Oracle) |

---

## 4. Container and Compose Design

### 4.1 Service definition (planned)

| Setting | Value | Rationale |
|---|---|---|
| Compose project name | `oracledock-studio` | Stable resource prefix, independent of folder naming |
| Service | `oracle-free` | Single database service |
| `image` | `container-registry.oracle.com/database/free@sha256:f988b0c04c4c386cd306a2a914c0d7a9702d83acc31b064a28ad8eb6278a8fba` | Reproducible; already cached |
| `container_name` | `oracledock-oracle` | Explicit, greppable, avoids the legacy names |
| `restart` | `unless-stopped` | Survives engine/Docker Desktop restart; respects explicit stop |
| `stop_grace_period` | `5m` | Prevent SIGKILL during Oracle shutdown (root cause of legacy exit 137) |
| `ports` | `${ORACLE_BIND_HOST:-127.0.0.1}:${ORACLE_PORT:-1521}:1521` | Local-only by default; configurable |
| `volumes` (data) | `oracledock_oracle_data:/opt/oracle/oradata` | Persistence |
| `volumes` (init) | `./database/init/00_bootstrap.sh:/opt/oracle/scripts/startup/00_bootstrap.sh:ro` | Sourced on every container start; keeps `sql/` out of the image's runner |
| `volumes` (sql) | `./database/init/sql:/opt/oracle/initdb:ro` | Numbered modules applied by the bootstrap |
| `volumes` (db scripts) | `./database/scripts:/opt/oracle/scripts/db:ro` | Backup/restore/health helpers |
| `volumes` (health) | `./config/oracle:/opt/oracle/scripts/healthcheck:ro` | Project-controlled readiness probe |
| `volumes` (backup) | `./backups:/opt/oracle/backups` | Logical backup destination |
| `environment` | `ORACLE_PWD`, `DEMO_SCHEMA_PASSWORD`, `DEMO_SCHEMA`, `ORACLE_CHARACTERSET=AL32UTF8`, `AUTO_MEM_CALCULATION=false` | Supported image variables only; no invented variables |
| `healthcheck` | `bash /opt/oracle/scripts/healthcheck/healthcheck.sh`, interval 30 s, timeout 15 s, retries 5, start_period 900 s | Oracle first-boot DB creation can exceed 5 minutes on this hardware |
| `shm_size` | default (64 MiB) initially | Preserves scarce RAM; revisit only if Oracle reports shared-memory errors |
| `ulimits` | `nofile: 1024:65536` | Safe baseline; Free image docs do not require more |
| `networks` | `oracledock_net` | Isolation and deterministic DNS name `oracle-free` |
| Named volume | `oracledock_oracle_data` (explicit `name:`) | Survives `docker compose down` (without `-v`) and `--force-recreate` |
| Named network | `oracledock_net` (explicit `name:`) | Stable, identifiable |

Deliberately **not** used:

- `ORACLE_SID` and `ORACLE_PDB`: the Free image fixes them to `FREE` and `FREEPDB1`; setting them is misleading.
- `mem_limit`: with 3.75 GiB total, a hard cap risks an OOM kill of Oracle; `AUTO_MEM_CALCULATION=false` already sizes the DB at ~2 GB.
- `ENABLE_ARCHIVELOG=true` for the first version: archive logs consume scarce disk. Logical backups are the primary strategy; enabling archive logging is documented as an extension.
- Docker Swarm `deploy` keys: this is a single-host Compose deployment.

### 4.2 Environment contract (`.env` / `.env.example`)

| Variable | Required | Used by | Notes |
|---|---|---|---|
| `ORACLE_PWD` | yes | Oracle image | SYS/SYSTEM/PDBADMIN. Never committed; never echoed |
| `ORACLE_PORT` | no (1521) | Compose port mapping | Host port |
| `ORACLE_BIND_HOST` | no (127.0.0.1) | Compose port mapping | Set `0.0.0.0` only when remote access is explicitly required |
| `DEMO_SCHEMA_PASSWORD` | yes | Bootstrap script | Password for `ORACLEDOCK_DEMO`; separate from admin password |
| `DEMO_SCHEMA` | no (`ORACLEDOCK_DEMO`) | Bootstrap + tests | Schema identifier (validated as an unquoted identifier) |
| `ORACLE_HOST` | no (127.0.0.1) | Python tests | Test client target |
| `ORACLE_SERVICE` | no (`FREEPDB1`) | Python tests / clients | Service name |

`.env.example` contains placeholders only. `.env` is gitignored. Compose uses `${VAR:?message}` for required values so a missing secret fails fast with a clear message.

**Known limitation:** the supported Oracle image interface takes the admin password through an environment variable, so `docker inspect` can reveal it to a local user with Docker access. This is documented rather than hidden. Mitigations: strong unique passwords, `.env` protected by host ACLs, localhost-only publishing, no password in logs, rotation procedure in the docs. Podman-style secrets are not used because the target runtime is Docker Desktop.

---

## 5. Persistence Model

```mermaid
flowchart LR
  A["docker compose up -d"] --> B{"volume exists and<br/>contains datafiles?"}
  B -- "no / empty" --> C["create database FREE<br/>create PDB FREEPDB1<br/>run setup scripts"]
  B -- "yes" --> D["open existing database<br/>instance recovery if needed"]
  C --> E[("oracledock_oracle_data")]
  D --> E
  E --> F["docker compose stop"]
  F --> G["docker compose up -d"]
  G --> D
  E --> H["docker compose up -d --force-recreate<br/>(container replaced, volume kept)"]
  H --> D
```

Properties:

- Data is **outside** the container lifecycle; removing/recreating the container does not remove the volume.
- `docker compose down` keeps the named volume. `docker compose down -v` would delete it and is **forbidden** by project policy.
- The legacy containers have no volume, which is precisely why they are fragile; the new design removes that failure mode.
- The persistence test uses `--force-recreate` on the project container and verifies a marker row after restart. It never deletes a volume.

---

## 6. Initialization Design

### 6.1 Execution semantics

**Runtime discovery (Phase 3).** The pinned 26ai Free image ships a prebuilt
database in `/opt/oracle/oradata` (`.FREE.created`, `.prebuiltdb`). Docker copies
that content into a fresh named volume, so the container always starts with an
existing database and the image's `scripts/setup` hook (first-creation only)
never fires. The hook that does run is `/opt/oracle/scripts/startup`, sourced by
the image's `runUserScripts.sh` on **every container start** (verified in
`runOracle.sh` and in the container log). The bootstrap is mounted there and
guards itself: it synchronises the demo user on every start, and applies
`sql/01..05` only when the schema is not yet initialized (`FORCE_INIT=1`
re-applies them).

To remove ambiguity about ordering and to avoid putting a password into a SQL file, the startup directory contains exactly one `.sh` entry point, and the SQL modules live outside it:

```text
/opt/oracle/scripts/startup/
`-- 00_bootstrap.sh          # one sourced entry point (every start)
/opt/oracle/initdb/
|-- 01_create_schema.sql
|-- 02_create_tables.sql
|-- 03_insert_sample_data.sql
|-- 04_create_indexes.sql
`-- 05_verification.sql
```

The image's `runUserScripts.sh` iterates its target directory non-recursively
and **sources** `*.sh` files (`. "$f"`). Keeping `sql/` at `/opt/oracle/initdb`
means the image never executes those files directly; the bootstrap alone owns
ordering and error handling. Because the bootstrap is sourced, it avoids `set -e`
(which would leak into the image's startup shell) and avoids a success-path
`exit`; hard failures call `exit 1` on purpose.

`00_bootstrap.sh`:

1. validates `DEMO_SCHEMA`, `ORACLE_PDB` and `DEMO_SCHEMA_PASSWORD` before any SQL runs;
2. waits (max 5 min) until the instance accepts SYSDBA connections;
3. waits (max 5 min) until `FREEPDB1` is `READ WRITE`;
4. creates or updates `ORACLEDOCK_DEMO` in `FREEPDB1` through a 0600 temp SQL file, so the password never appears in `argv`;
5. grants only the required object privileges (no DBA/RESOURCE role);
6. skips SQL when the schema is already initialized, unless `FORCE_INIT=1`;
7. otherwise executes `sql/01..05` in lexical order with `WHENEVER SQLERROR EXIT FAILURE`;
8. prints progress so the container log is an audit trail.

Each SQL module begins with `ALTER SESSION SET CONTAINER = FREEPDB1;` because
SQL*Plus connects as `SYS` in the CDB root. Statements use fully qualified
names (`oracledock_demo.departments`); `CURRENT_SCHEMA` is deliberately **not**
changed, so catalog assertions use `ALL_*`/`DBA_*` views with explicit owner
predicates.

This is the only justified deviation from the suggested tree: the SQL files live
outside the image's script directories so they cannot be executed independently,
and the bootstrap is the single, ordered, credential-aware entry point.

### 6.2 Re-applying initialization

`scripts/init.ps1` (and `make init`) invokes the same idempotent bootstrap inside the running container with an explicit re-apply flag:

```text
docker compose exec -T -e FORCE_INIT=1 oracle-free bash /opt/oracle/scripts/startup/00_bootstrap.sh
```

Idempotency rules:

- tablespace/user creation is guarded by data-dictionary checks;
- tables and indexes are created through PL/SQL blocks that ignore `ORA-00955`/`ORA-01408` (already exists);
- sample data is loaded with `MERGE` on natural keys (no duplicates on re-run); reporting lines are applied in a second pass because Oracle validates the self-referencing foreign key per row;
- the SQL modules are skipped on normal restarts once `PERSISTENCE_LOG` exists;
- verification raises an exception if counts/constraints do not match expectations, so a failed init fails loudly.

### 6.3 Demo schema

Schema/user: `ORACLEDOCK_DEMO`  
Tablespace: `ORACLEDOCK_DATA` (smallfile, autoextend, bounded)

| Table | Key design |
|---|---|
| `DEPARTMENTS` | `department_id` PK; `department_name` NOT NULL UNIQUE; `location` |
| `EMPLOYEES` | `employee_id` PK; `email` NOT NULL UNIQUE; `last_name` NOT NULL; `hire_date` NOT NULL; `salary` CHECK >= 0; `department_id` FK; `manager_id` self-FK |
| `PROJECTS` | `project_id` PK; `project_name` NOT NULL UNIQUE; `budget` CHECK >= 0; `status` CHECK in a fixed domain; `department_id` FK |
| `EMPLOYEE_PROJECTS` | composite PK (`employee_id`, `project_id`); FKs to both parents; `role`, `allocated_pct` (0-100), `assigned_on` |
| `PERSISTENCE_LOG` | `marker_id` PK; `marker_value` NOT NULL UNIQUE; `created_at` — only used by the persistence test |

Indexes (beyond PK/unique constraints):

- `IX_EMPLOYEES_DEPARTMENT(department_id)`, `IX_EMPLOYEES_MANAGER(manager_id)`, `IX_EMPLOYEES_NAME(last_name, first_name)`
- `IX_PROJECTS_DEPARTMENT(department_id)`, `IX_PROJECTS_STATUS(status)`
- `IX_EP_PROJECT(project_id)`

The sample data is small, realistic, and deterministic (fixed IDs/natural keys) so verification queries and tests are stable.

---

## 7. Health and Readiness Model

A running container is not a ready database. The project health check runs inside the container as `oracle`:

| Check | Method | Failure means |
|---|---|---|
| Instance reachable | `sqlplus -s -L / as sysdba` succeeds | Instance down / still starting |
| CDB open | `SELECT open_mode FROM v$database` = `READ WRITE` | Instance mounted but not open |
| PDB open | `SELECT open_mode FROM v$pdbs WHERE name='FREEPDB1'` = `READ WRITE` | PDB not open |
| Listener | `lsnrctl status` succeeds and advertises `Service "FREEPDB1" has ...` | Listener down or service not registered |
| SQL execution | `SELECT 1 FROM dual` as SYSDBA | Instance not accepting SQL |

Container state mapping:

```text
starting  -> before start_period ends or while probes fail
healthy   -> all checks pass for the configured retries
unhealthy -> checks keep failing after start_period/retries
```

Schema and data checks are intentionally **not** part of the Docker health check (so that a backup-restore session does not flip the container to unhealthy). They are covered by the test suite and by `05_verification.sql`.

The image's own health check (`CHECK_DB_FILE`) is replaced by this project health check to make the readiness criteria explicit and auditable.

---

## 8. Testing Strategy

Python 3.11 with `python-oracledb` in **thin mode** (pure Python, no Oracle client, nothing extra installed system-wide). Tests use `unittest` from the standard library; a virtual environment is created under `.venv/` (gitignored).

| Test file | Verifies | Method |
|---|---|---|
| `tests/test_database_connection.py` | Container is healthy; TCP connection to `127.0.0.1:1521/FREEPDB1`; `SELECT 1 FROM dual`; demo identity; `SYS_CONTEXT('USERENV','CON_NAME') = 'FREEPDB1'`; DB version >= 23; port bound to loopback | `oracledb.connect` as demo user |
| `tests/test_initialization.py` | Tables `DEPARTMENTS`, `EMPLOYEES`, `PROJECTS`, `EMPLOYEE_PROJECTS`, `PERSISTENCE_LOG` exist; PK/FK counts; six `IX_*` indexes; expected row counts; joins; `&` literal; dedicated tablespace; manager hierarchy; marker insert | `USER_TABLES`, `USER_CONSTRAINTS`, `USER_INDEXES`, data queries |
| `tests/test_persistence.py` | A committed marker survives container recreation; the data directory is the named volume | Insert marker → `docker compose up -d --force-recreate` → wait healthy → reconnect → marker present |
| `tests/test_backup_restore.py` | Data Pump export produces a non-empty dump; restore into `ORACLEDOCK_DEMO_RESTORE` matches source row counts | Container-side `expdp`/`impdp`, no password in argv |

Operational rules:

- Tests never delete a volume, a container, or a legacy database.
- The persistence test targets **only** `oracledock-oracle` and its own named volume.
- Non-optional tests fail (not skip) when the database or Docker is unavailable, so results stay honest.
- The two state-changing suites are opt-in (`ORACLEDOCK_RUN_PERSISTENCE`, `ORACLEDOCK_RUN_BACKUP_TESTS`) and skip with an explicit message unless enabled; `scripts/test.ps1` sets both flags deliberately.
- `scripts/test.ps1` runs preflight (Compose healthy), the Python suite, and returns non-zero on failure (exit 4).

---

## 9. Backup and Restore Design

### 9.1 Logical backup (primary, implemented)

Data Pump is Oracle's supported logical export/import mechanism and is appropriate for an academic demonstration.

```text
Host                                  Container
./backups  <-- bind mount -->  /opt/oracle/backups
                                    |
                          DIRECTORY object ORACLEDOCK_BACKUP
                                    |
                          expdp / impdp dump files + logs
```

Backup flow (`database/scripts/backup.sh`, orchestrated by `scripts/backup.ps1`):

1. Confirm container is healthy.
2. Ensure `ORACLEDOCK_BACKUP` directory object exists (created idempotently as SYSDBA).
3. Write a parameter file with mode 600 inside the container:

```text
userid="system/<password>@//127.0.0.1:1521/FREEPDB1"
directory=ORACLEDOCK_BACKUP
schemas=ORACLEDOCK_DEMO
dumpfile=oracledock_demo_<timestamp>.dmp
logfile=oracledock_demo_<timestamp>.log
flashback_time=systimestamp
```

4. Run `expdp parfile=<file>`: the connect string (including the password) is only inside the 0600 parfile, never in `argv`.
5. Delete the parameter file via a trap.
6. Verify the dump exists, is non-empty, and the log reports successful completion; compute and print a SHA-256 checksum.
7. Exit non-zero on any failure.

`flashback_time` gives a transactionally consistent logical export. It is not a physical backup.

Restore flow (`database/scripts/restore.sh`):

1. Verify the dump file exists and is readable.
2. Default target is a **separate schema** `ORACLEDOCK_DEMO_RESTORE` via `remap_schema=ORACLEDOCK_DEMO:ORACLEDOCK_DEMO_RESTORE`, with `table_exists_action=skip` and `exclude=user` (the script pre-creates the target schema with a throw-away password; importing the dump's `CREATE USER` object would raise `ORA-31684`).
3. Compare row counts between source and restored schema.
4. Overwriting the live demo schema requires an explicit flag and operator confirmation; it is not the default.

### 9.2 Physical backup (documented extension)

- Requires `ENABLE_ARCHIVELOG=true` at database creation time, which cannot be enabled retroactively by an environment variable.
- Would use RMAN inside the container and consume significant disk on this host.
- Not implemented in v1; the rationale and prerequisites are documented in `docs/BACKUP_RESTORE.md`.

### 9.3 Explicitly not claimed

Copying a live Docker volume or the container's `/opt/oracle/oradata` directory is **not** a consistent backup. The documentation will say so and will not present `docker cp` of live datafiles as a backup procedure.

---

## 10. Security Design

| Concern | Control |
|---|---|
| Secrets in Git | `.env` gitignored; `.env.example` placeholders only; CI scan blocks tracked `.env` and embedded passwords |
| Secrets in images | No custom Dockerfile; no credentials baked into images |
| Secrets in logs | Scripts never print passwords; Data Pump parameter file is mode 600 and removed; `set -x` is not used |
| Local exposure | Port bound to `127.0.0.1` by default; `0.0.0.0` only by explicit configuration |
| Least privilege | Demo user gets only `CREATE SESSION/TABLE/SEQUENCE/VIEW/PROCEDURE/TRIGGER/TYPE/SYNONYM`, a quota, and its own tablespace |
| Credential visibility | Documented limitation: image-level env var is visible to local Docker users. Strong unique passwords and host ACLs are the mitigation |
| Legacy credentials | Never printed; treated as compromised-by-design (env vars) and not reused for the new platform |
| Destructive commands | Not present in scripts; stop uses `docker compose stop`; restore defaults to a separate schema |
| Supply chain | Official Oracle image pinned by digest |
| Data at rest | Not encrypted in v1; TDE (`CONFIGURE_TDE`, `ENCRYPT_TABLESPACES`) exists in the image but is out of scope for the demo; documented as a future improvement |

---

## 11. Resource Sizing

| Resource | Allocation | Notes |
|---|---|---|
| Docker VM RAM | 3.75 GiB (fixed by host) | Only one Oracle instance may run |
| Oracle DB memory | ~2 GB (`AUTO_MEM_CALCULATION=false`) | Matches the configuration that ran healthily for 4 h in the legacy container |
| vCPU | 8 shared | No CPU limit; avoid parallel heavy workloads |
| Disk (new volume) | 4.1 GB measured for `/opt/oracle/oradata` | `C:` had 20.96 GB free at Gate 2; keep ≥8 GB free for backups/logs |
| Host port | 1521/tcp | Legacy `oracle-db` must stay stopped to avoid conflict |
| Startup time | 5–15 min for first database creation | Health `start_period` = 900 s |

Operational recommendations: do not suspend the host while the DB runs (WSL2 clock drift was observed in the legacy logs); avoid running other memory-heavy containers during the demonstration; keep Docker Desktop updated only between demonstrations.

---

## 12. Failure Modes and Handling

| Failure | Detection | Handling |
|---|---|---|
| Docker Desktop not running | `scripts/start.ps1` preflight `docker info` | Clear message, exit code 1; no partial actions |
| Missing `.env` | Preflight file check + Compose `${VAR:?}` | Instructs the operator to copy `.env.example`; exit 2 |
| Port 1521 already bound | Preflight `docker ps --filter publish=<port>` | Report the owning container; suggest `ORACLE_PORT`; exit 3 |
| First boot takes longer than expected | Health state `starting` | Wait loop with timeout; log tail on timeout |
| Database unhealthy | `docker inspect` health status | Print last health output and recent logs; exit 3 |
| Initialization failure | Bootstrap exits non-zero; `05_verification.sql` raises | Setup stops; logs show the failing script; re-run after fix with `scripts/init.ps1` |
| Disk full during DB creation | Docker errors / host free-space preflight | Preflight requires a minimum free-space threshold; refuse to start below it |
| Unclean shutdown | Exit 137 in `docker inspect` | `stop_grace_period: 300s`; next start performs instance recovery; verify with health + tests |
| Volume accidentally removed | Expected datafiles/table missing | Tests fail loudly; restore from the latest Data Pump dump; never silently recreate |
| Time drift warnings | Oracle alert log | Informational; avoid host sleep; no data action required |
| Image tag drift | Compose uses a digest | Reproducible by construction |

---

## 13. Project Structure (implemented in Phase 2)

```text
oracledock-studio/
|-- compose.yaml
|-- .env.example
|-- .gitignore
|-- .gitattributes
|-- requirements-dev.txt          # oracledb 3.4.2, PyYAML 6.0.3
|-- README.md
|-- Makefile                      # optional convenience
|
|-- config/
|   `-- oracle/
|       `-- healthcheck.sh
|
|-- database/
|   |-- init/
|   |   |-- 00_bootstrap.sh
|   |   `-- sql/
|   |       |-- 01_create_schema.sql
|   |       |-- 02_create_tables.sql
|   |       |-- 03_insert_sample_data.sql
|   |       |-- 04_create_indexes.sql
|   |       `-- 05_verification.sql
|   `-- scripts/
|       |-- backup.sh
|       |-- restore.sh
|       `-- healthcheck.sh         # delegates to config/oracle/healthcheck.sh
|
|-- tests/
|   |-- db_helpers.py
|   |-- test_database_connection.py
|   |-- test_persistence.py
|   |-- test_initialization.py
|   `-- test_backup_restore.py
|
|-- docs/
|   |-- ENVIRONMENT_AUDIT.md
|   |-- ARCHITECTURE.md
|   |-- INSTALLATION.md
|   |-- CONFIGURATION.md
|   |-- DATABASE.md
|   |-- BACKUP_RESTORE.md
|   |-- TROUBLESHOOTING.md
|   `-- TESTING.md
|
|-- scripts/
|   |-- _common.ps1
|   |-- start.ps1
|   |-- stop.ps1
|   |-- status.ps1
|   |-- logs.ps1
|   |-- test.ps1
|   |-- backup.ps1
|   |-- init.ps1
|   `-- restore.ps1
|
|-- backups/                      # bind-mounted at runtime; .gitkeep only
|-- .venv/                        # gitignored
`-- .github/
    `-- workflows/
        `-- validate.yml
```

The single-file bootstrap mount plus external `sql/` directory is a deliberate
addition to the suggested tree (Section 6.1). `test_backup_restore.py`,
`init.ps1`/`restore.ps1`, `_common.ps1` and `db_helpers.py` make the workflows
usable rather than manual. All other paths match the requested layout.

---

## 14. Requirements Traceability

| Project objective | Design element | Verification |
|---|---|---|
| Oracle in a Docker container | `oracle-free` service, official image | `compose ps`, logs |
| Compose orchestration | `compose.yaml` | `docker compose config`, CI YAML check |
| Persistent storage | `oracledock_oracle_data` volume | `test_persistence.py` |
| Automated SQL initialization | `/opt/oracle/scripts/startup` + bootstrap | `test_initialization.py`, container logs |
| Health checks | project `healthcheck.sh` | `docker inspect` health output |
| Connection testing | Python thin-mode client | `test_database_connection.py` |
| Reproducible configuration | digest pin, `.env.example`, docs | CI, clean re-run |
| Credential safety | `.env`/gitignore/CI scan/localhost bind | CI secret scan, review |
| Persistence after recreation | volume + `--force-recreate` test | recorded test result |
| Documentation | 8 docs + README | CI presence checks |

---

## 15. Implementation Plan and Approval Gates

| Gate | Deliverables | Docker impact | Approval |
|---|---|---|---|
| 0 | Audit + architecture (this phase) | none | Disk remediation decision |
| 1 | Compose, env template, gitignore, SQL, tests, scripts, docs skeleton; `docker compose config --quiet` | none | — |
| 2 | Named volume + container created (prebuilt DB copied); startup hook initializes schema; healthy state | new resources only | **required** (approved) |
| 3 | Connection/initialization tests; persistence test via `--force-recreate` | restart own container | **required** (approved, passed) |
| 4 | Backup, verified restore into separate schema, documentation of results | temporary schema | **required** (approved, passed) |
| 5 | CI workflow, README, final validation checklist, screenshots optional | none | — (static CI in place) |
| 6 | Optional lightweight status UI evaluation; git commit | none / new optional service | **required** |

Safety invariants for every gate:

- The legacy containers, their writable layers, all 75 existing volumes, and all existing networks remain untouched.
- No prune, `docker rm`, `docker volume rm`, or `docker compose down -v`.
- No claim of success without captured command output.

**Current status:** Gates 1-4 complete and runtime-verified on 2026-11-16.
Gate 2 created `oracledock_net`, `oracledock_oracle_data` and
`oracledock-oracle`; the prebuilt database started and the startup hook applied
the schema. Gate 3 passed all 19 local tests, including a marker surviving
`docker compose up -d --force-recreate` with a new container ID. Gate 4 passed
the Data Pump round trip: `src_rows=12 dst_rows=12 src_tables=5 dst_tables=5`
in `ORACLEDOCK_DEMO_RESTORE`. Gate 5 static checks live in
`.github/workflows/validate.yml`; no git commit has been made yet (Gate 6
decision pending).

---

## 16. Decisions

Resolved and approved:

1. Resource names: `oracledock-oracle`, `oracledock_oracle_data`,
   `oracledock_net`, project `oracledock-studio`.
2. Port published on `127.0.0.1:1521` by default.
3. Legacy containers preserved untouched; their data is not required for the
   deliverable and is not migrated.
4. `python-oracledb` installed only inside `.venv` on the host.
5. Image pinned by digest; no custom Dockerfile.
6. No optional UI in v1.

Outstanding:

1. Optional Gate 6 (lightweight status UI evaluation) and the first git commit.
2. Approval to commit once verification and documentation are complete.
