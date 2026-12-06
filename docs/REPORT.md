<section class="cover">
<div class="cover-kicker">TECHNICAL REPORT · PROJECT 20</div>
<h1 class="cover-title">OracleDock<br><span>Studio</span></h1>
<p class="cover-sub">Design, deployment and verification of a containerized Oracle AI Database 26ai Free platform with a local operations console</p>
<div class="cover-meta">
<div><div class="k">Document</div><div class="v">Final technical report · v1.2</div></div>
<div><div class="k">Date</div><div class="v">4 December 2026</div></div>
<div><div class="k">Host</div><div class="v">Windows 11 · Docker Desktop</div></div>
</div>
<div class="cover-stats">
<div><b>19/19</b><small>Runtime tests</small></div>
<div><b>120</b><small>Backend tests</small></div>
<div><b>17/17</b><small>Browser checks</small></div>
<div><b>992 s</b><small>Full gate</small></div>
</div>
<img class="cover-shot" src="screenshots/overview.png" alt="OracleDock Studio console overview">
<div class="cover-foot"><span>ORACLEDOCK STUDIO · LOCAL-FIRST DATABASE PLATFORM</span><span>127.0.0.1:1521 / FREEPDB1</span></div>
</section>

<section class="toc-page">
<div class="eyebrow">Navigation</div>
<h1>Contents</h1>
<div class="toc-grid">
<div>
<a href="#exec-summary"><span class="num">00</span><span class="t">Executive Summary</span></a>
<a href="#intro"><span class="num">01</span><span class="t">Introduction</span></a>
<a href="#requirements"><span class="num">02</span><span class="t">Requirements and Scope</span></a>
<a href="#environment"><span class="num">03</span><span class="t">Environment and Constraints</span></a>
<a href="#architecture"><span class="num">04</span><span class="t">Platform Architecture</span></a>
<a href="#database"><span class="num">05</span><span class="t">Database Design</span></a>
<a href="#implementation"><span class="num">06</span><span class="t">Platform Implementation</span></a>
<a href="#console"><span class="num">07</span><span class="t">Operations Console</span></a>
</div>
<div>
<a href="#security"><span class="num">08</span><span class="t">Security and Safety</span></a>
<a href="#testing"><span class="num">09</span><span class="t">Testing and Evidence</span></a>
<a href="#operations"><span class="num">10</span><span class="t">Operations Runbook</span></a>
<a href="#discussion"><span class="num">11</span><span class="t">Discussion and Trade-offs</span></a>
<a href="#limitations"><span class="num">12</span><span class="t">Limitations and Future Work</span></a>
<a href="#conclusion"><span class="num">13</span><span class="t">Conclusion</span></a>
<a href="#references"><span class="num">14</span><span class="t">References</span></a>
<a href="#appendix-api"><span class="num">A</span><span class="t">Console API Reference</span></a>
<a href="#appendix-repo"><span class="num">B</span><span class="t">Repository Inventory</span></a>
<a href="#appendix-evidence"><span class="num">C</span><span class="t">Evidence Summary</span></a>
</div>
</div>
<div class="toc-note">
<b>Reading note.</b> The report describes the delivered system, not an intended design. Every platform guarantee cited here was exercised on the audited host; the console was additionally verified page by page against the live database and then by a 17-check Playwright suite. Secrets are deliberately excluded, and the legacy containers named in this report were only inspected, never modified. The design rationale and residual risks are recorded in <a href="decisions/README.md">ADRs</a> and the <a href="THREAT_MODEL.md">threat model</a>.
</div>
<div class="kpi-grid" style="margin-top:10mm;">
<div class="kpi"><b>0</b><small>Legacy containers modified</small></div>
<div class="kpi"><b>2.45 GB</b><small>Disk free at final preflight</small></div>
<div class="kpi"><b>40</b><small>Seed rows verified</small></div>
<div class="kpi"><b>9</b><small>Console pages exercised</small></div>
</div>
</section>

<div class="section-intro">
<div class="big">SUMMARY</div>
<p>A reproducible, persistent and testable Oracle deployment on a constrained Windows host, extended with an operator console that preserves every platform guarantee.</p>
</div>

# Executive Summary {#exec-summary}

OracleDock Studio answers a practical infrastructure question: can a current Oracle database be made reproducible, observable and recoverable on a developer-grade Windows machine without weakening the host or touching pre-existing containers? The delivered system does so with a single, digest-pinned Oracle AI Database 26ai Free container, a named volume, idempotent initialization, container-side health checks, Data Pump backup and a non-destructive restore path. A 19-test runtime gate proves the guarantees against the live database; the complete gate passed in **991.918 seconds** on 16 November 2026.

The project then adds a second contribution: a **local operations console** that turns the audited PowerShell workflow into a browser application. The console is deliberately not a general database administration tool. It is a narrow, read-mostly operator surface with a SELECT-only SQL workbench, typed confirmation tokens for lifecycle mutations, live job output, backup inventory, evidence-aware test execution and a redacted settings view. The React SPA and FastAPI backend run on the host, bind only to `127.0.0.1:8090`, and call the same PowerShell wrappers that were already verified. The browser never receives a Docker socket, database password or arbitrary command execution.

A fifth contribution closes the operational loop: **named backup schedules** with run-now and skip-next overrides plus checksum-gated **dump retention**. Any number of schedules live in SQLite, each with a rule — a fixed interval (1–168 hours), a daily wall-clock time, or a weekly weekday pattern — and its own retention and catch-up policy. A background worker inside the console process evaluates them every 20 seconds, guarded by a cross-process SQLite lock so a second worker cannot double-fire. Due schedules submit the same verified backup job used everywhere else; after a verified dump lands, auto-prune may run. Retention deletes only `.dmp` files plus their sidecars and matching logs inside the backups directory, recomputes its plan immediately before unlinking, and is blocked while any backup or restore job is queued or running. It remains deliberately narrow: the only off-site protection is an opt-in copy target. An opt-in per-user Windows Scheduled Task (`scripts/schedule-task.ps1`) can keep the console — and therefore the scheduler — running hidden at logon, but the scheduler loop itself still lives inside the console process. An optional outbound webhook (`ORACLEDOCK_NOTIFY_WEBHOOK`) posts a minimal JSON event when any job reaches a terminal state; delivery is best-effort on a daemon thread and failures are audit-logged, never job-fatal.

A final assurance pass added supporting artefacts: a **17-check Playwright suite** that asserts live browser behaviour without executing lifecycle, backup-apply or restore actions; a read-only **`doctor.ps1` preflight** that checks declaration, persistence, binding, legacy-container boundaries and safety invariants; and **five architecture decision records plus a one-page threat model** that state why the system is built this way and which risks remain. These additions do not replace the 19-test runtime gate; they make its console surface and its boundaries easier to audit. A later pass extended the scheduler into multiple named schedules with interval, daily and weekly rules, per-schedule catch-up policy, run-now/skip-next controls and a cross-process lock; the backend suite grew from 89 to 120 tests.

<div class="kpi-grid">
<div class="kpi"><b>19/19</b><small>Platform tests passed</small></div>
<div class="kpi"><b>12 = 12</b><small>Restore row parity</small></div>
<div class="kpi"><b>120</b><small>Backend tests passed</small></div>
<div class="kpi"><b>17/17</b><small>Browser checks passed</small></div>
</div>

The strongest evidence is behavioural rather than descriptive. A marker row survived `docker compose up -d --force-recreate` while the container identity changed and the named volume remained. A Data Pump export restored into a separate schema with exactly matching table and row counts (5 tables, 12 rows in the compared table). The console executed a grouped SELECT against `FREEPDB1` and returned five rows in 1,920 ms; its connection probe answered in 97 ms. Twelve screenshots capture the nine pages in dark and light themes, including a live query result and a successful connection test.

The work also documents its boundaries. The image's first-ever boot path, password-policy branches and destructive `--replace` restore are not automated. The system is single-node, has no authentication because it is loopback-only, and does not claim high availability. Those are conscious scope decisions, recorded in Section 12 rather than hidden. Within that scope, the platform and console meet their objectives: a reproducible Oracle environment, evidence-backed persistence and recovery, and a safer, more legible way to operate it.

<div class="callout ok"><b>Bottom line.</b> The platform is deployed, persistent, restorable and verified; the console is built, tested, visually exercised, browser-tested and documented. The added evidence is deliberately read-only with respect to platform state.</div>



<div class="section-intro">
<div class="big">01</div>
<p>Why the project exists, what it set out to prove, and how the delivered system is bounded.</p>
</div>

# 1. Introduction {#intro}

Containerized databases are easy to start and surprisingly hard to trust. A `docker run` command can produce a running Oracle instance in minutes, yet leave unresolved questions: Is the image the one that was reviewed? Where does the data actually live? Does initialization survive a restart? Can the data be restored? Does a health check test the database or only the process? On a shared developer machine, an additional risk appears: a cleanup command aimed at the new project can silently damage unrelated, older containers.

OracleDock Studio was undertaken as Project 20 to answer those questions with a small, auditable platform rather than a collection of commands. The design target was not maximum feature count. It was a deployment that another operator could understand, start, stop, back up, restore and verify without improvising, and whose guarantees are demonstrated by tests and captured evidence.

## 1.1 Objectives

1. **Reproducibility.** Pin the Oracle image by digest and declare the entire runtime in `compose.yaml`.
2. **Persistence.** Store all database files in a named volume that survives container replacement and is never deleted by project scripts.
3. **Recoverability.** Provide logical backup and a restore path that can be verified without overwriting live data by default.
4. **Operability.** Expose health, logs, lifecycle actions and tests through scripts with stable exit codes, then through a browser console for day-to-day use.
5. **Safety.** Do not modify legacy containers, do not expose secrets, do not accept arbitrary SQL mutations, and do not offer destructive primitives.
6. **Evidence.** Capture status, test logs, checksums and screenshots so claims can be checked rather than believed.

## 1.2 Delivered artefacts

The repository contains the Compose platform, idempotent SQL initialization, container-side health and backup scripts, PowerShell operator wrappers, Python runtime tests, architecture and operations documentation, a FastAPI backend, a React single-page console, 120 backend tests, a 17-check Playwright suite, a read-only preflight script, eleven ADRs, a threat model, a production frontend build, twelve screenshots and an evidence folder. The console is served by the same backend process and adds no new network listener beyond `127.0.0.1:8090`.

## 1.3 Scope and non-goals

The system is a **single-node development and demonstration platform**. It is not a production cluster: there is no RAC, Data Guard, PDB isolation strategy for multiple tenants, load balancing, centralized monitoring or role-based access control. The console does include a backup scheduler, but it is deliberately scoped — multiple named schedules with interval, daily and weekly rules evaluated inside the console process — an opt-in Scheduled Task can keep that process alive at logon — and off-site copies limited to an operator-configured directory; job notifications are limited to an optional operator-configured webhook. The console is intentionally not a replacement for SQL Developer, APEX or enterprise monitoring. It is an operator surface for this platform, with a deliberately narrow mutation surface. These boundaries keep the implementation auditable and the test matrix meaningful.



<div class="section-intro">
<div class="big">02</div>
<p>Requirements were written so that each one has a concrete verification method and a recorded outcome.</p>
</div>

# 2. Requirements and Scope {#requirements}

## 2.1 Functional requirements

| ID | Requirement | Verification | Result |
|---|---|---|---|
| R1 | Run Oracle 26ai Free from an immutable, digest-pinned image | Inspect image reference; compose config | Met |
| R2 | Publish the listener only on host loopback | Test asserts `127.0.0.1` binding | Met |
| R3 | Keep all database state in a named volume | Inspect mount type; persistence test | Met |
| R4 | Initialize schema, tables, seed data and indexes idempotently | Re-run bootstrap; 5-table catalog checks | Met |
| R5 | Provide a truthful container health check | Compose health status; direct SQL probe | Met |
| R6 | Produce a logical backup with checksum | Data Pump export; SHA-256 sidecar | Met |
| R7 | Restore safely and compare source/target counts | Isolated schema restore; 12/12 rows, 5/5 tables | Met |
| R8 | Survive container replacement without data loss | Marker before/after `--force-recreate` | Met |
| R9 | Provide scripted lifecycle with stable exit codes | Script review and failure-path checks | Met |
| R10 | Provide an operator console without weakening R1–R9 | Page-by-page live exercise; 120 backend tests; 17 Playwright checks | Met |
| R11 | Schedule verified backups and bound dump retention safely | Schedule/retention unit and API tests; live run-now and preview evidence | Met |

## 2.2 Non-functional requirements

| Quality | Target | How it is addressed |
|---|---|---|
| Reproducibility | Same declared state on every start | Compose file, digest pin, bind-mounted init and health scripts |
| Safety | No accidental destruction of project or legacy state | Volume-only persistence; no prune/down-v; typed tokens; read-only legacy projection |
| Observability | Operator can see status, logs and evidence | Status aggregation, log tails, job console, acceptance checks |
| Performance on constrained host | Usable within 3.75 GiB Docker VM | Memory-bounded Oracle settings, cached status/metrics, sequential jobs |
| Maintainability | Clear separation of concerns | SQL modules, container scripts, PowerShell wrappers, FastAPI services, SPA pages |
| Testability | Every guarantee has a check | 19 runtime tests, 120 backend tests, 17 browser checks, preflight and static CI |

## 2.3 Constraints

- **Host resources.** Docker Desktop runs an 8-vCPU / 3.75 GiB WSL2 VM; Oracle and Docker CLI work must fit that budget.
- **Legacy state.** `oracle-db` and `funny_mccarthy` are inspected read-only and never started, stopped or removed.
- **Secrets.** Passwords live in a git-ignored `.env` and are never printed, committed or returned by the API.
- **No destructive shortcuts.** `down -v`, `volume rm`, `prune` and equivalent cleanup are excluded from scripts and console.
- **Single machine.** There is no external orchestrator, ingress or certificate authority; the loopback console has no login.



<div class="section-intro">
<div class="big">03</div>
<p>The host was audited before design decisions were fixed; its limits shaped the architecture.</p>
</div>

# 3. Environment and Constraints {#environment}

## 3.1 Audited host

| Item | Value |
|---|---|
| Operating system | Windows 11, PowerShell 5.1 |
| Container runtime | Docker Desktop 4.52.0, Engine 29.0.1, Compose 2.40.3 |
| Docker VM | WSL2, 8 vCPU, 3.75 GiB RAM |
| Host storage | 237.3 GB volume; 2.45 GB free at final preflight (below the 10 GB guard) |
| Python | 3.13 virtual environment at repository root |
| Node.js / npm | v24.18.0 / 10.9.2 |
| Database image | `container-registry.oracle.com/database/free@sha256:f988b0c04c4c386cd306a2a914c0d7a9702d83acc31b064a28ad8eb6278a8fba` |
| Published endpoint | `127.0.0.1:1521/FREEPDB1` |
| Observed Docker latency | First status ≈17.5 s; metrics ≈13.7 s; cached in the console |

## 3.2 Implications for the design

The memory ceiling ruled out an unbounded automatic SGA/PGA. `AUTO_MEM_CALCULATION=false` keeps the instance inside a predictable budget, and the container's `stop_grace_period: 5m` avoids converting a normal Oracle shutdown into SIGKILL and exit code 137. Slow Docker CLI calls led to server-side caching (status 20 s, metrics 15 s) and a sequential job runner rather than concurrent mutations. The tight disk budget reinforced digest pinning and a no-prune policy: the image is large enough that re-pulling or duplicating it is operationally expensive. The final preflight reports 2.45 GB free and correctly flags this as a warning rather than hiding it.

<div class="callout"><b>Constraint that became a feature.</b> Because the host could not afford speculative Docker work, the console was designed around cached read models and a single serialized mutation queue. That is simpler to reason about, easier to audit, and a better fit for a single-node platform than a general-purpose task system.</div>

## 3.3 Constraints translated into design rules

| Constraint | Design rule | Observable consequence |
|---|---|---|
| 3.75 GiB Docker VM | `AUTO_MEM_CALCULATION=false`; bounded SGA/PGA | Oracle coexists with the VM budget; no OOM kill observed |
| Slow Docker CLI | Cache status 20 s and metrics 15 s; serialize jobs | Interface stays responsive; first status may take seconds |
| Low disk headroom | Digest pin, no prune, small demo tablespace | No duplicate image pull; volume is the only growth path |
| Legacy containers | Read-only status projection only | No console or wrapper path can start or remove them |

These rules are not abstract preferences; each one is visible in the implementation and in the observed behaviour. The report treats the environment as a design input rather than an inconvenience to be ignored.

<div class="section-intro">
<div class="big">04</div>
<p>One Compose service, one persistent volume, one loopback endpoint, and a host-side control plane.</p>
</div>

# 4. Platform Architecture {#architecture}

<figure class="diagram">
<img src="diagrams/platform-architecture.svg" alt="Platform architecture: Windows host, Compose project, Oracle container, named volume and console">
<figcaption><b>Figure 1.</b> Platform architecture. The only stateful location is the named volume; every other host path is a read-only bind mount or operational output. The console reaches Oracle through a connection pool and reaches Docker only through audited PowerShell wrappers.</figcaption>
</figure>

## 4.1 Components and responsibilities

| Component | Responsibility | State |
|---|---|---|
| `oracledock-oracle` | Oracle 26ai Free instance, CDB `FREE`, PDB `FREEPDB1` | Database files in named volume |
| `oracledock_oracle_data` | Persistent `/opt/oracle/oradata` | Source of truth |
| `oracledock_net` | Private bridge network for the service | Ephemeral |
| `database/init` | Bootstrap hook and SQL modules | Read-only bind |
| `config/oracle` | In-container health probe | Read-only bind |
| `database/scripts` | Backup, restore and health helpers | Read-only bind |
| `backups/` | Data Pump dumps, logs and SHA-256 sidecars | Host directory |
| `scripts/*.ps1` | Lifecycle, backup, restore, tests, console launch | Host automation |
| `apps/studio` | FastAPI backend and React SPA | SQLite job/audit state |

## 4.2 Storage and lifecycle

The named volume is mounted at `/opt/oracle/oradata` and is the **only** durable database location. Initialization scripts are bind-mounted read-only, so they can be reviewed and versioned without becoming hidden image state. The bootstrap hook (a startup script, not the image's setup hook) detects an initialized schema and exits, making restart fast and idempotent. `FORCE_INIT=1` is the explicit escape hatch for re-applying SQL modules; it is not used during normal lifecycles.

Container replacement is a normal operation, not a data event. `docker compose up -d --force-recreate` produces a new container ID while the volume remains attached. The persistence test inserts a UUID marker, recreates the container, waits for health, and verifies the marker exactly once. This is the strongest single proof that the architecture, rather than a lucky restart, preserves state.

## 4.3 Network and endpoint

The listener is published to `${ORACLE_BIND_HOST:-127.0.0.1}:${ORACLE_PORT:-1521}`. The default and the verified configuration use loopback only. The service name `FREEPDB1` is exposed to clients, and the demo schema connects with ordinary credentials; the tests never read or use the administrative password for a SYSDBA client connection because thin mode cannot perform that login. The console binds separately to `127.0.0.1:8090`, so both the database and the operator surface remain local.

## 4.4 Startup and initialization sequence

1. Docker Compose creates the private network and attaches the named volume.
2. Oracle starts from the prebuilt image; the image's setup hook is bypassed because the database already exists in the image.
3. The startup hook `00_bootstrap.sh` runs. It waits for the listener/PDB, checks whether `ORACLEDOCK_DEMO` is initialized, and either exits or applies the SQL modules in order.
4. SQL modules create the tablespace, schema, tables, constraints, seed data, indexes and verification output.
5. The health check probes the PDB with SQL, not merely `tnsping`, and reports healthy only when the database is genuinely usable.
6. The console starts separately on the host and opens a python-oracledb pool against the published endpoint.

<div class="callout"><b>Two ordering bugs found and fixed during deployment.</b> First, `SET SERVEROUTPUT ON` had to precede the PL/SQL block that used `DBMS_OUTPUT`, otherwise verification output was lost. Second, `ALTER SESSION SET CONTAINER` had to run before the directory/DDL work inside the bootstrap; placing it after the first connection attempt caused misleading failures. Both fixes are reflected in the committed scripts, not just in the runbook.</div>

## 4.5 Health and failure semantics

A container that is running is not necessarily a database that is usable. The health check therefore executes SQL against `FREEPDB1` and returns healthy only when the PDB accepts a query. The 30-second interval is frequent enough to detect a stopped listener, while the 15-minute start period prevents the first boot from being misclassified as a failure. `restart: unless-stopped` restarts a crashed container, but it does not loop forever after an operator deliberately stops it.

The console mirrors this semantics without inventing a second source of truth. A stopped container appears as stopped; an unreachable listener appears as a database error while preserving the container projection; a failed wrapper appears as a failed job with its exit code and streamed output. Read endpoints degrade individually, so a database problem does not erase the last known container state, and a slow Docker CLI does not block a SQL query.

<div class="section-intro">
<div class="big">05</div>
<p>A small relational model with real constraints, enough data to exercise joins, and an operational table for persistence evidence.</p>
</div>

# 5. Database Design {#database}

<figure class="diagram">
<img src="diagrams/schema-erd.svg" alt="Entity relationship diagram for DEPARTMENTS, EMPLOYEES, PROJECTS, EMPLOYEE_PROJECTS and PERSISTENCE_LOG">
<figcaption><b>Figure 2.</b> Logical schema. The five-table model covers master data, a self-referencing hierarchy, a many-to-many assignment table and an operational evidence table. The ERD reflects the delivered constraints, including the composite primary key on `EMPLOYEE_PROJECTS`.</figcaption>
</figure>

## 5.1 Tables and constraints

| Table | Rows | Key design points |
|---|---:|---|
| `DEPARTMENTS` | 5 | Primary key, unique name, timestamp default |
| `EMPLOYEES` | 12 | Unique email, salary check, department FK, manager self-FK |
| `PROJECTS` | 6 | Department FK, status check with four states, budget and date checks |
| `EMPLOYEE_PROJECTS` | 12 | Composite PK, two FKs, allocation percentage check |
| `PERSISTENCE_LOG` | 5 | Identity PK, unique marker, timestamp; used by persistence tests |

The schema deliberately includes constraints that a naive demo would omit. There are five primary keys, four foreign keys, five check constraints and three unique constraints. `EMPLOYEES.manager_id` references the same table, so the seed data is inserted in two passes: employees without managers first, then the manager update. This avoids a self-referential insert-order failure and leaves a hierarchy that the tests can traverse.

## 5.2 Seed data and verification

The seed set is small but relational: five departments, twelve employees, six projects and twelve assignments. The workbench sample query groups employees by department and produces five rows, which makes it easy to distinguish "query returned nothing" from "query returned the wrong shape". Initialization verification checks table counts, primary and foreign keys, index presence, seed row counts, a join, an ampersand literal and the dedicated tablespace. The `&` literal test is a regression guard for SQL*Plus substitution behavior; `SET DEFINE OFF` alone is not sufficient unless it is applied in the right place.

`PERSISTENCE_LOG` is intentionally separate from business data. It is not a log table in the application sense; it is an evidence anchor. Each persistence test inserts a UUID marker and later proves that row survived a container replacement. The unique constraint prevents duplicate markers while allowing markers to accumulate across runs, which is useful history rather than noise.

## 5.3 Tablespace and privileges

The demo schema owns a dedicated small tablespace, `ORACLEDOCK_DATA`, created with a 64 MiB initial size and bounded autoextend. The application user is intentionally not a DBA: it receives the privileges needed to create and use its objects, and the tests assert only catalog views that this user can read (`USER_*`). The restore path goes further: it creates a separate target schema with a throw-away in-memory password, grants only the object-creation privileges required for import, and verifies the result through SYSDBA without exposing that password.



<div class="section-intro">
<div class="big">06</div>
<p>Compose declarations, idempotent SQL, guarded backup and restore, and the engineering fixes that made them reliable.</p>
</div>

# 6. Platform Implementation {#implementation}

## 6.1 Compose service

The service is named `oracle-free`, the container `oracledock-oracle`, and the project `oracledock-studio`. The image is pinned by digest, the Oracle password and demo password are required variables with no defaults, and the character set defaults to `AL32UTF8`. The named volume is the only writable persistent mount; init SQL, health check and operational helpers are read-only binds. The health check runs every 30 seconds with a 15-minute start period, which accommodates the slow first boot on this hardware without flapping.

`stop_grace_period: 5m` is a deliberate reliability choice. Oracle needs time to shut down cleanly; the default ten seconds can force a kill and turn a normal stop into exit code 137. The container uses a private bridge network and publishes only the database port on loopback. No Docker socket is mounted into the container, and no host directory containing secrets is mounted writable.

## 6.2 Scripts and exit codes

PowerShell wrappers provide a stable operator interface: `start.ps1`, `stop.ps1`, `status.ps1`, `init.ps1`, `backup.ps1`, `restore.ps1`, `test.ps1`, `recreate.ps1`, `studio.ps1`, `schedule-task.ps1`, `e2e.ps1` and `doctor.ps1`. Shared helpers live in `_common.ps1`; a consistent exit-code contract distinguishes Docker prerequisites (1), configuration problems (2), unhealthy/conflict states (3), test failures (4) and operational failures (5). The console invokes the lifecycle wrappers rather than composing raw Docker commands, so the browser cannot drift from the verified operator path. `e2e.ps1` drives the browser suite; `doctor.ps1` performs read-only preflight checks and writes redacted evidence.

The wrappers intentionally do not hide output. A job streams stdout/stderr into the console, and the same scripts can be run manually for debugging. The console's port preflight uses a .NET `TcpListener` bind check rather than `Get-NetTCPConnection`, because the latter produced false negatives on the audited host while a process was clearly listening. That is a small example of environment-driven engineering rather than copy-pasted convention.

## 6.3 Backup and restore

Backup runs inside the container as a Data Pump schema export. The password is written to a `0600` parfile, never passed in argv and never printed. The export uses `flashback_time=systimestamp` for consistency, writes the dump and log directly into the host-mounted `backups/` directory, verifies the dump is non-empty and that the log reports success, and records a SHA-256 sidecar. The observed dump size is about 0.7 MB, which is plausible for this schema and keeps the recovery exercise cheap.

Restore is non-destructive by default. It remaps the export into `ORACLEDOCK_DEMO_RESTORE`, creating that schema if needed with a random in-memory password, granting only the required object privileges, and importing with `TABLE_EXISTS_ACTION=SKIP`. The script then compares source and target table/row counts through SYSDBA and emits a machine-readable summary. A `--replace` mode exists for the live schema but is not automated by the test suite because it is destructive; the console exposes only the isolated restore flow. The `exclude=user` import option was added after an early run attempted to recreate the source user, which is unnecessary and risky.

## 6.4 Engineering issues resolved

| Symptom | Root cause | Resolution |
|---|---|---|
| Verification output missing | `SET SERVEROUTPUT` executed after the PL/SQL block | Moved it before the block in every relevant script |
| Misleading bootstrap failures | `ALTER SESSION SET CONTAINER` ordering | Set the container before directory/DDL work |
| Restore attempted to recreate the source user | Data Pump exported user definition | Added `exclude=user`; target schema is prepared explicitly |
| PowerShell output not visible in CI/captured logs | Pipeline formatting behavior | Used `Out-Host` in helper output paths |
| Legacy status table crashed | Array/scalar assumption in PowerShell | Normalized to an array before projection |
| Port check false negative | `Get-NetTCPConnection` unreliable on this host | Replaced with a .NET listener bind check |
| Desktop hamburger visible on wide screens | Custom CSS unlayered, overriding utilities | Wrapped custom classes in `@layer components` |
| Chart bars invisible in first screenshots | Background tab throttling during headless capture | Brought page to front and waited for render conditions |

These are not cosmetic footnotes. They are the difference between a demo that appears to work and a platform whose failure modes have been observed and corrected.

## 6.5 Observed runtime profile

| Metric | Observed value | Interpretation |
|---|---|---|
| Container state | `running` / `healthy` | SQL health probe is succeeding, not just the process |
| Continuous uptime | 30,209 s at report capture | Stable across the working session |
| Demo schema footprint | 1.25 MiB in a 64 MiB tablespace | Small, bounded, cheap to back up |
| Newest dump size | ≈0.7 MB | Restore exercise is fast and repeatable |
| Status latency | 675 ms pool probe; Docker calls cached | Database is responsive; CLI dominates cold requests |

The profile is not a benchmark. It is a snapshot that supports the operational claims: the instance is healthy, the schema is small enough for frequent verification, and the console's caching choices keep the UI usable despite Docker CLI latency.

<div class="section-intro">
<div class="big">07</div>
<p>A narrow operator surface that makes the verified workflow legible without exposing a general-purpose control plane.</p>
</div>

# 7. Operations Console {#console}

<figure class="diagram">
<img src="diagrams/console-architecture.svg" alt="Console architecture: React SPA, FastAPI, Oracle pool, PowerShell wrappers and safety model">
<figcaption><b>Figure 3.</b> Console request and job architecture. The browser never holds Docker credentials or a database password. Mutations are delegated to the same PowerShell wrappers used by the operator; SQL is parsed and executed through a read-only connection.</figcaption>
</figure>

## 7.1 Design intent

The console began as a presentation layer for work that already existed. That constraint shaped it well. The backend does not reimplement Docker or Oracle logic; it reads state, invokes wrappers and records jobs. The frontend does not attempt to be a database IDE; it exposes the schema, a guarded workbench, backups, tests and logs with enough structure to make the platform's guarantees visible.

Nine pages cover the operational loop: Overview, Schema Explorer, Data Browser, SQL Workbench, Operations, Backups & Restore, Test Center, Logs and Settings. A command palette and a dark/light theme make the interface usable on a developer desktop, but neither changes the security model. The SPA is built by Vite and served by FastAPI; in development, Vite proxies `/api` to the backend.

## 7.2 Stack and structure

| Layer | Technology | Role |
|---|---|---|
| UI | React 19.3, React Router 7, TanStack Query 5 | Pages, routing, cached server state |
| Styling | Tailwind CSS 4.3, custom component layer, lucide icons | Design system and dark/light themes |
| Editor | CodeMirror 6 + SQL language + One Dark | SQL editing with keyboard execution |
| Charts | Recharts 3.10 | Row-count and database metrics |
| API | FastAPI, Pydantic, uvicorn | Typed endpoints, SPA fallback, job control |
| Data access | python-oracledb 3.4.2 thin mode | Pooled connections, read-only SQL |
| Local state | SQLite (WAL) | Jobs, audit trail, query history |
| Automation | PowerShell 5.1 wrappers | Docker lifecycle, backup, restore, tests |

The backend is split into focused modules: `config.py` loads `.env`, `db.py` owns the pool and read-only transaction, `store.py` owns SQLite, `sql_guard.py` validates SQL, `sql_service.py` executes it, `catalog.py` handles schema and paging, `metrics.py` caches database metrics, `docker_state.py` performs read-only Docker queries, `service.py` aggregates status, `jobs.py` queues and streams work, `backups.py` inventories dumps and evaluates retention, `scheduler.py` runs the multi-schedule rule engine under a cross-process lock, and `evidence.py` summarizes acceptance checks. Routers stay thin.

## 7.3 Job system

Jobs are sequential. A single worker executes one wrapper at a time, which avoids concurrent lifecycle operations and makes output ordering deterministic. The API returns a job ID immediately; the SPA polls status and displayed output. Cancellation kills the PowerShell process tree with `taskkill /PID <pid> /T /F`, and the job is marked interrupted if the backend stops while work is in flight. Transitions are written to SQLite for audit. This is intentionally less general than a distributed task queue and more honest for a local platform: there is exactly one machine and one database, so there is no reason to pretend otherwise.

## 7.4 Scheduled backups and retention

Schedules live in SQLite (`backup_schedules`): `name`, `kind`, rule fields, `enabled`, `retention_keep` (1–50), `auto_prune`, `catch_up`, `next_run_at` and last-run fields. Three rule kinds are supported: `interval` (every N hours, 1–168, anchored to the last run), `daily` (at a `run_at` wall-clock time in UTC) and `weekly` (at `run_at` on selected `days_of_week`, 0 = Monday). `next_occurrence` computes the next fire time purely from the rule and `next_run_at`, so missed windows are evaluated deterministically. A daemon thread inside the backend wakes every 20 seconds, holds a cross-process SQLite lock for its whole tick (so a second console process or worker cannot double-fire), reconciles any in-flight scheduled job — including one adopted after a restart — and submits a normal `backup` job through the same sequential worker for each due schedule. Scheduled runs share the single job worker, so at most one scheduled backup is in flight; a second due schedule waits for the next tick. Pending job-to-schedule mapping lets the worker attribute each finished run to the schedule that queued it, including runs adopted after a console restart.

The `catch_up` policy controls downtime behaviour: `run` fires the backup as soon as a tick finds the schedule overdue; `skip` advances `next_run_at` to the next future occurrence without firing, but only when the schedule is overdue by more than one full period — smaller lateness still fires, so a briefly delayed tick does not silently drop a run. Run-now submits the same backup path immediately without resetting the schedule's cadence, and skip-next recomputes `next_run_at` past the upcoming occurrence. Duplicate names return 409, unknown fields are rejected, and schedule mutations that would leave an enabled schedule without a computable next run are refused. Schedule CRUD, run-now and skip-next all reject with HTTP 409 while another backup or restore is busy.

A **disk guard** protects every backup submission path — manual, run-now and scheduled — with a single check inside the job submitter. When free space on the backups volume drops below `ORACLEDOCK_BACKUP_MIN_FREE_GB` (default 1 GB), submission is refused with a clear error, no job row is created, and a due schedule records one deduplicated `blocked` audit event per outage instead of spamming the trail; it fires normally on the first tick after space recovers. The guard fails open only when the filesystem cannot be measured at all, and the schedules endpoint reports the current `free_gb`/`min_free_gb` so the console can warn before a run is attempted. Retention needs no guard — it only deletes.

Retention is a separate, explicitly confirmed operation. `POST /api/backups/retention/preview` returns a read-only plan; `apply` requires the typed token `PRUNE`, refuses to run while a job is busy, and only deletes dumps whose `.sha256` sidecar still verifies — re-checking the checksum immediately before each removal. Deletion removes the `.dmp`, its sidecar and its matching `.log`, nothing else — and by default it is not immediate: removed files move to a timestamped `.trash/` folder inside the backups directory and are permanently purged only after `ORACLEDOCK_BACKUP_TRASH_DAYS` (default 7). Setting `ORACLEDOCK_BACKUP_TRASH=0` restores permanent deletion. An optional per-schedule **`history_keep`** (1–500, off by default) extends the same confirmed pass to operator history: the newest-N bound also prunes `restore_*.log` transcripts and their `.manifest.json` companions inside the backups folder, and finished job rows in SQLite beyond that count — queued and running jobs are never touched. The preview reports both scopes, the apply audit records both counts, and auto-prune applies whichever bounds the schedule configures. When `auto_prune` is enabled, the scheduler applies retention only after a scheduled backup finishes successfully **and** the produced dump verifies. Unverified, read-only or missing dumps are reported as protected, never deleted. The live archive was exercised through preview and a real scheduled run; destructive apply was verified by unit and API tests but deliberately not run against the evidence archive.

Off-site protection is a single operator-configured directory. `ORACLEDOCK_BACKUP_COPY_DIR` names a second location — a NAS share, second disk or synced folder. After every successful backup job, the console copies the new `.dmp` and its `.sha256` sidecar there only after the source re-verifies, then re-hashes the copied dump so a truncated transfer is reported rather than trusted; the outcome is audit-logged as `backup.replicate`. The copy target lives outside the backups directory, so retention and `.trash` never touch it — off-site copies survive archive pruning by design. There is no cloud upload, encryption of the copy, or re-verification schedule for older copies.

## 7.5 SQL safety

The workbench accepts one statement, parsed with sqlglot against the Oracle dialect. Only `SELECT` and set operations are accepted. Data-modifying statements, DDL, PL/SQL blocks, multiple statements, `SELECT ... INTO`, `FOR UPDATE` and row-locking constructs are rejected. The text is capped at 20,000 characters and the requested row limit is clamped to 1–1000. The connection itself also runs inside `SET TRANSACTION READ ONLY`, so a parser bypass would still hit a database-enforced read-only transaction. A query timeout prevents a runaway statement from occupying the pool indefinitely.

This is defense in depth, not a claim of perfect SQL sandboxing. A read-only user and a read-only transaction are the real boundaries; the parser is the usability and error-message layer.

## 7.6 Page highlights

<div class="shot-grid">
<figure class="shot"><img src="screenshots/workbench-results.png" alt="SQL workbench with grouped query results"><figcaption><b>Workbench.</b> A grouped SELECT returned five rows in 1,920 ms; history and row caps are visible.</figcaption></figure>
<figure class="shot"><img src="screenshots/operations.png" alt="Operations page with lifecycle actions and job console"><figcaption><b>Operations.</b> Lifecycle actions require typed tokens; the job console streams wrapper output.</figcaption></figure>
</div>

<div class="shot-grid">
<figure class="shot"><img src="screenshots/schema.png" alt="Schema explorer showing tables, columns and constraints"><figcaption><b>Schema explorer.</b> Catalog detail is read directly from Oracle's data dictionary and exportable.</figcaption></figure>
<figure class="shot"><img src="screenshots/backups.png" alt="Backup inventory with checksums and restore actions"><figcaption><b>Backups.</b> Dump inventory includes checksums, size and isolated restore controls; below it named backup schedules with interval/daily/weekly rules, run-now, skip-next and guarded retention preview.</figcaption></figure>
</div>

The overview page carries the acceptance story: container health, endpoint, digest, volume, schema size, disk, acceptance checklist and recent audit events. The test center runs six live acceptance checks or the full 19-test gate with a `FULL` token. The settings page proves configuration without revealing it: passwords are reported as `password_configured`, environment values are masked, and paths are shown for operator orientation.

## 7.7 Build and verification

The frontend builds with `tsc && vite build`. The current production bundle is about 1.2 MB of JavaScript, driven by CodeMirror and Recharts; Vite emits a chunk-size warning but the build succeeds. The backend has 120 passing tests covering the SQL guard, the signed audit chain, the backup schedule rules and retention policy, and API smoke contracts, using pytest with a module-scoped FastAPI test client. Headless Chrome was used to exercise all nine pages, not just the API: screenshots were captured after waiting for skeletons and page conditions, and interactive states were verified for query execution and connection testing.

Those interactions are now captured as an executable Playwright suite using the installed Chrome binary. The suite asserts live status and component health, theme persistence, the `Ctrl K` palette, schema and data pages, the sample SELECT, `DELETE FROM employees` rejection with HTTP 400, the typed-token operations guard, backup inventory, the schedule save/pause round trip with a read-only retention preview, the restore proof manifest, audit chain verification with filters, signature and offline-bundle endpoints, the connection probe, the redacted environment fingerprint and mobile layout. It performs no lifecycle, backup-apply or restore action; the Operations test asserts that no `POST /api/ops/*` request is sent. All 17 checks passed in about two minutes against the running console.

## 7.8 Database Observability Center

A read-only monitoring layer (`app/monitoring/`, ADR-012) turns the console into a monitoring workstation without new infrastructure. A single daemon collector samples predefined read-only queries on configurable intervals — health and sessions every 30 s, tablespaces every 60 s, invalid objects every 5 minutes — through a dedicated `ORACLEDOCK_MONITOR` user holding `CREATE SESSION` plus `SELECT` on an explicit list of `V$*`/`DBA_*` views (provisioned by the bootstrap only when `MONITOR_SCHEMA_PASSWORD` is set; the demo schema is never granted DBA). Container CPU and memory come from read-only `docker stats --no-stream`/`inspect`; Oracle DB CPU is a documented `V$SYS_TIME_MODEL` delta — the two are never conflated.

Results land in `studio.db` as bounded snapshots, numeric samples and latest-payload state; rows older than a configurable retention window are pruned hourly. A deterministic rule engine reconciles findings into deduplicated alerts with an OPEN/ACKNOWLEDGED/RESOLVED lifecycle, first/last-seen timestamps, incident duration and per-rule explainable diagnostics (what was measured, why it matters, labelled potential causes, suggested investigation). Alert open/resolve transitions join the signed audit trail; routine polling does not. The `/observability` page exposes eight tabs — overview cards, session explorer, tablespace utilisation with trends, resource charts, long-running queries, invalid objects, the alert centre and collection health — and the Overview page carries a compact monitoring summary. Every response carries `collected_at`/`status`/`stale`, so unavailable or stale data is always distinguishable from live zeros. Verified live with the Docker engine stopped: the collector runs, marks Oracle modules `UNAVAILABLE`, fires the unreachable and per-module alerts, and the UI renders the degraded state honestly.

<div class="section-intro">
<div class="big">08</div>
<p>Safety is enforced by what the system cannot do, not only by what its documentation asks operators to avoid.</p>
</div>

# 8. Security and Safety {#security}

## 8.1 Threats and controls

| Threat | Control | Residual risk |
|---|---|---|
| Accidental data loss from cleanup commands | No prune/down-v/volume removal in scripts or console; named volume is the only persistent state | An operator with shell access can still run destructive Docker commands manually |
| SQL mutation through the workbench | Parser allowlist, single statement, read-only transaction, read-only user, row/time limits | A database privilege bug would be more serious; the demo user is not a DBA |
| Secret leakage through UI or logs | `.env` stays server-side; API returns only `password_configured`; values masked; no full `docker inspect` | Host filesystem access remains privileged |
| Remote access to the console | Bind to `127.0.0.1`; no LAN exposure; no auth because no network surface | Port forwarding or a reverse proxy would invalidate this assumption |
| Arbitrary command execution | Browser can submit only named ops; backend invokes fixed wrappers, never shell strings from user input | A wrapper bug would still be reachable through the allowlist |
| Dump path traversal | Dump names validated against the backup directory; download resolves inside it | Symlink attacks on the host directory are out of scope |
| Interference with legacy containers | Read-only status projection; no lifecycle endpoints for them | Docker-level access could still modify them |
| CSRF from a local malicious page | No cookies/auth; mutation endpoints require JSON tokens validated server-side; loopback only | A local process that can reach 8090 can attempt requests; do not expose the port |

## 8.2 Confirmation as a control, not a dialog

The UI uses typed confirmation tokens (`STOP`, `RESTART`, `RECREATE`, `RESTORE`, `FULL`) and validates them **server-side**. A client-side dialog alone would be a speed bump; the backend rejects a missing or incorrect token even if the request is crafted directly. Recreate is further constrained to `--force-recreate` on the project service, never `down -v`. Restore defaults to the isolated `_RESTORE` schema. The full test gate is opt-in and requires the `FULL` token because it recreates the container and takes roughly sixteen minutes.

## 8.3 Secret handling

The `.env` file is git-ignored and required by Compose; `.env.example` contains placeholders only. Scripts read credentials from the environment or `.env` without echoing them. Backup and restore use temporary parfiles with restrictive permissions, and the restore target uses a random password that exists only in memory. Evidence files are redacted projections; the checksum file contains hashes and paths, not credentials. The repository hygiene CI job rejects tracked `.env`, `.dmp` and obvious secret patterns.

<div class="callout"><b>Known boundary.</b> Loopback-only is a security assumption, not a substitute for authentication. If the console were ever exposed beyond the host, it would need authentication, TLS, CSRF protection and role separation before use. The README and console documentation state this explicitly.</div>

## 8.4 Decision records and threat model

Safety claims are easier to review when the reasoning is durable. Eleven short ADRs record the decisions that shape the platform: one named volume as the only persistent state, a loopback-only unauthenticated console, a SELECT-only workbench, read-only treatment of pre-existing containers, the absence of destructive Docker primitives, the evidence-gated schedule/retention model, the multi-schedule rule engine with its cross-process lock, the optional history bound on retention, the `.trash/` quarantine before purge, the optional job webhook, and verified off-site dump replication. Each record states the context, decision, consequences and rejected alternatives.

The companion [threat model](THREAT_MODEL.md) maps trust boundaries from the browser through FastAPI and the PowerShell wrappers to Docker and the named volume. It lists eleven threats with mitigations, verification and residual risk. The explicit assumptions are a single-user workstation, a trusted loopback interface, a real git-ignored `.env`, and no direct host access for an attacker. It deliberately excludes remote service hardening, high availability, host-level privilege escalation and the trustworthiness of whatever directory the operator designates as the off-site copy target. This document is a scope statement, not a claim that the host itself is trusted.



<div class="section-intro">
<div class="big">09</div>
<p>Claims are tied to commands, exit codes and captured output. The full gate is the primary source of truth.</p>
</div>

# 9. Testing and Evidence {#testing}

## 9.1 Platform test matrix

| Suite | What it proves | State mutation |
|---|---|---|
| `test_database_connection.py` | DSN reachability, demo identity, PDB context, version, health, loopback binding | None |
| `test_initialization.py` | Tables, keys, indexes, seed counts, join, literal handling, tablespace, hierarchy, evidence table | Temporary rows only |
| `test_persistence.py` | Volume mount, marker survival across `--force-recreate`, container identity change, volume existence | Recreates container (opt-in) |
| `test_backup_restore.py` | Export succeeds and is non-empty; isolated import matches table/row counts | Writes dump, adds restore schema |

The safe suites ran in about 30 seconds. The persistence run passed 18 tests. The full gate, including backup/restore, passed **19 tests in 991.918 seconds**. The full run used a freshly dropped restore schema so that the import created every object and inserted every row before verification. The captured log is `docs/evidence/tests.txt`.

<figure class="shot">
<img src="screenshots/tests.png" alt="Test center showing acceptance checks and suite history">
<figcaption><b>Figure 4.</b> Test center. Six acceptance checks summarize the live platform; the safe suite and full 19-test gate are available as streamed jobs. The screenshot was captured after a live run.</figcaption>
</figure>

## 9.2 Persistence proof

The persistence test is the architectural centrepiece. It inspects the container mounts and asserts that `/opt/oracle/oradata` is a **volume**, not a bind mount. It inserts a UUID marker into `PERSISTENCE_LOG`, commits, recreates the container with `--force-recreate`, waits for health, asserts that the container ID changed and the volume still exists, then reconnects and asserts the marker is present exactly once. The observed marker was `persistence-09b1e7a423764800afc7882feb37d13c`.

This test does not use `down -v` or volume deletion, and it deliberately leaves markers in place. The unique constraint makes repeated runs safe and turns the table into a small, queryable history of persistence proofs. The console exposes the same text as evidence rather than inventing a separate health claim.

## 9.3 Restore proof

The backup/restore test exported the demo schema and imported it into `ORACLEDOCK_DEMO_RESTORE`. The verification summary was:

```text
{'target': 'ORACLEDOCK_DEMO_RESTORE', 'src_rows': '12', 'dst_rows': '12',
 'src_tables': '5', 'dst_tables': '5',
 'log': '.../restore_oracledock_demo_restore_20261116T125047Z.log'}
```

Row and table parity is necessary but not sufficient for a full recovery claim; the test also confirms the dump exists, is non-empty and has a success log. It does not exercise point-in-time recovery, corrupt-dump handling or the destructive `--replace` mode. Those gaps are documented in Section 12.

## 9.4 Console tests and UI verification

The backend tests are fast and isolated: SQL-guard cases cover statement count, DML/DDL/PLSQL rejection, locking clauses, `SELECT INTO`, length limits and set operations; audit tests prove the hash chain and Ed25519 signatures detect tampering; schedule and retention tests cover rule validation, next-occurrence computation for all three kinds, catch-up policies, skip-next, restart adoption of an in-flight job, auto-prune after a manual run-now, cross-process lock exclusivity including a real second OS process, busy-queue behaviour, verified-only deletion and auto-prune gating; API cases cover health, status shape, schema listing, guarded SQL, the schedule CRUD round trip including 409 busy responses, retention preview/apply and the audit verify contract. They run with pytest and a module-scoped FastAPI test client. The frontend build is type-checked before bundling.

UI verification was intentionally behavioural. Headless Chrome was driven over the DevTools protocol because the installed Chrome build refused the simpler `--screenshot` path with a "multiple targets" error. The working method launches Chrome with a remote debugging port, calls `Page.bringToFront`, waits for skeletons to disappear and chart animations to finish, then captures the page. This avoided a false negative in which chart bars were invisible because the page was throttled in a background tab.

The screenshots record the live state: healthy container, 5 tables and 40 rows, six acceptance checks, a five-row grouped query in 1,920 ms, a 97 ms connection probe, and both themes. The image gallery is in `docs/screenshots/`.

## 9.5 Browser acceptance suite

`scripts/e2e.ps1` runs `npm run test:e2e` against the live console and captures the result in `docs/evidence/e2e.txt`. The Playwright configuration uses the installed Chrome executable, so no browser download is required. It uses one worker, a 90-second test timeout and one retry for browser-startup flakiness. The suite covers seventeen behaviours: live Overview state and component health, theme toggle, `Ctrl K` navigation, schema constraints, real data rows, the sample SELECT, SQL-guard rejection, typed-token dialog with no mutation request, backup checksums, the schedule enable/pause round trip with a read-only retention preview that never applies, the restore proof manifest, audit chain verification and filters, signature/bundle endpoints, connection probe, environment fingerprint without secrets and mobile layout without horizontal overflow.

The mobile check found a real defect rather than a bad assertion: implicit grid columns allowed long audit text to force a 525-pixel layout on a 390-pixel viewport. The grids were changed to `grid-cols-1` on small screens; the check now passes with zero horizontal overflow. This is why browser assertions add value beyond screenshots: they catch interaction and layout regressions that a static capture can miss.

## 9.6 Read-only preflight

`scripts/doctor.ps1` is a preflight and self-check for the host. It verifies Docker engine availability, `.env` presence and git-ignore status, Compose validity, image digest pinning, the named volume, container health, loopback port binding, read-only legacy-container projection, absence of destructive tokens in project scripts, free disk space, backup count, console availability and browser evidence. It prints only PASS/WARN/FAIL lines and writes `docs/evidence/doctor.txt`; it never starts, stops, removes or prunes anything, and it never prints a full `docker inspect` payload or a credential value.

The final run reported **12 PASS, 1 WARN, 0 FAIL**. The warning is honest: 2.45 GB free on the project drive, below the script's 10 GB guard. A warning is not hidden as a success, and no cleanup action is suggested by the script. The preflight turns the project's safety rules into a repeatable check rather than a paragraph in a README.

## 9.7 Continuous integration

The GitHub Actions workflow validates what can be validated without a 13.8 GB image or a live Oracle instance: `docker compose config`, Python compilation and imports, PowerShell parsing on `windows-latest`, `shellcheck` on container scripts, repository hygiene, and a console job that installs backend requirements, runs pytest, runs `npm ci`, builds the frontend and lists the Playwright suite. Runtime tests remain local because the image pull and database boot dominate cost. The split is explicit: static checks on every push, runtime and browser evidence on the audited host.

## 9.8 Evidence inventory

| Artefact | Content |
|---|---|
| `docs/evidence/status.txt` | Container, health, image, endpoint, volume, disk, backup count, legacy projection |
| `docs/evidence/tests.txt` | Full 19-test gate, persistence marker, restore parity, final result |
| `docs/evidence/inspect.json` | Redacted container identity, state, mounts and health check |
| `docs/evidence/volume.json` | Volume name and mountpoint |
| `docs/evidence/checksums.txt` | SHA-256 for captured dumps |
| `docs/evidence/e2e.txt` | 17 Playwright checks, exit code and timings |
| `docs/evidence/doctor.txt` | 12 PASS / 1 WARN / 0 FAIL preflight result |
| `docs/THREAT_MODEL.md` | Trust boundaries, eleven threats, controls and residual risks |
| `docs/decisions/ADR-001..007` | Seven accepted architecture decisions |
| `docs/screenshots/*.png` | Twelve console screenshots covering all pages and key interactions |

## 9.9 Threats to validity

- **Host-specific timing.** Docker CLI latency and the 3.75 GiB VM are properties of this machine; the 992-second gate is evidence for this environment, not a portable performance claim.
- **Point-in-time screenshots.** The images capture one healthy state. They are accompanied by text evidence and executable tests so that a stale screenshot cannot carry the argument alone.
- **CI coverage.** Static CI validates syntax, buildability and suite discovery, but the Oracle runtime gate and the browser suite are local because the image, database boot and running console are too expensive for hosted runners. The report does not present CI as runtime proof.
- **Browser scope.** The Playwright suite uses the installed Chrome build and seventeen representative flows; it is not a cross-browser matrix or a full state machine of every page.

<div class="section-intro">
<div class="big">10</div>
<p>The commands an operator needs on a normal day, and the commands they should never run.</p>
</div>

# 10. Operations Runbook {#operations}

## 10.1 Daily commands

```powershell
# Platform status and health
.\scripts\status.ps1

# Start, stop, restart
.\scripts\start.ps1
.\scripts\stop.ps1
.\scripts\recreate.ps1        # --force-recreate; volume preserved

# Backup and isolated restore
.\scripts\backup.ps1
.\scripts\restore.ps1         # newest dump -> ORACLEDOCK_DEMO_RESTORE

# Tests
.\scripts\test.ps1
.\scripts\test.ps1 -IncludePersistence
.\scripts\test.ps1 -IncludePersistence -IncludeBackupRestore

# Console
.\scripts\studio.ps1 -Open
.\scripts\schedule-task.ps1 -Action Register   # optional: keep console+scheduler alive at logon

# Read-only evidence
.\scripts\doctor.ps1
.\scripts\e2e.ps1
```

The launcher checks backend imports, installs missing Python packages, rebuilds the SPA when `src/` is newer than `dist/`, refuses an occupied port and starts uvicorn. It propagates the backend's exit code so a failed start is visible to automation. The default port is 8090; use `-Port` only if it is free.

## 10.2 Prohibited operations

The following are outside the project's safety contract and must not be used to "clean up" the environment:

```text
docker compose down -v
docker volume rm oracledock_oracle_data
docker system prune / docker volume prune
docker rm -f oracledock-oracle   # use stop.ps1 instead
```

The legacy containers `oracle-db` and `funny_mccarthy` are not part of this project. They may be inspected read-only, but must not be started, stopped or removed. Any cleanup proposal that enumerates Docker resources globally is unsafe on this host.

## 10.3 Recovery procedure

1. Confirm the problem with `status.ps1` and the console Overview; distinguish container health, listener, and SQL failure.
2. Inspect logs with `logs.ps1` or the Logs page; do not print environment variables or full `docker inspect` output.
3. If the container is unhealthy, try `stop.ps1` then `start.ps1`; allow up to 15 minutes for a clean boot on this host.
4. If the container is healthy but data is wrong, run the safe tests, then the full gate. Do not restore over live data as a first response.
5. If recovery is required, run `backup.ps1` first if possible, then restore into the isolated `_RESTORE` schema and compare counts before considering `--replace`.
6. Record the outcome in the audit trail and update evidence if the platform state changed.

## 10.4 Console operations

The Overview and Schema pages are read-only. The Workbench is read-only at the parser and transaction layers. Operations requires a typed token and streams output; closing the browser does not cancel a job, but the backend can cancel it by ID. Backups can be downloaded and restored into the isolated schema; the full gate requires `FULL`. The Backups page also manages named schedules (interval, daily or weekly rules; enable/pause, keep count, auto-prune, catch-up policy), offers run-now and skip-next, and shows a read-only retention preview; applying retention requires the `PRUNE` token and is refused while a job is busy. Settings is informational except for the connection probe. The console has no user management because it has no remote users.



<div class="section-intro">
<div class="big">11</div>
<p>What the design buys, what it costs, and why the trade-offs are appropriate for a single-node academic platform.</p>
</div>

# 11. Discussion and Trade-offs {#discussion}

## 11.1 Why a named volume rather than bind-mounted data files

A bind mount would make database files visible in the repository tree, which is convenient for inspection but dangerous for backups, permissions and accidental commits. A named volume keeps state out of the source tree, works consistently with Docker Desktop's VM, and makes the persistence guarantee easy to state and test. The cost is that file-level access requires a container or `docker volume` commands; that is acceptable for an Oracle platform, where direct file manipulation is not a normal operator task.

## 11.2 Why no authentication

The console binds to loopback and has no remote users. Adding a login would create the appearance of multi-user security without solving host-level access, and would add password storage, session management and CSRF surface to a local tool. The honest choice is to keep the surface local and document the assumption. If the console were exposed, authentication would be mandatory; the report states that boundary rather than implying the current design is internet-safe.

## 11.3 Why sequential jobs

Concurrent lifecycle operations on one database are usually a bug, not a feature. A single worker makes output ordering deterministic, prevents two restores from racing, and simplifies cancellation. The cost is that a long full gate blocks other jobs; that is acceptable because the gate is an explicit, occasional action and the UI shows its progress.

## 11.4 Why parser-based SQL restriction

A read-only database user and read-only transaction are the enforceable boundaries. The parser adds clear errors before a statement reaches Oracle and blocks multi-statement input that a naive executor might split. Relying on the parser alone would be weaker; relying only on the database would produce less helpful errors. The combination is the right trade-off for a workbench that is intentionally SELECT-only.

## 11.5 Why the console calls PowerShell instead of the Docker API

The wrappers already encoded the verified lifecycle, exit codes and safety checks. Calling them preserves a single operational path and keeps Docker out of the browser's trust boundary. The cost is process spawn overhead and Windows-specific scripting, which is acceptable because the platform is explicitly Windows-hosted. A future Linux port would replace the wrapper layer, not the API contract.



<div class="section-intro">
<div class="big">12</div>
<p>Explicit gaps are part of the result: they define what the evidence does and does not support.</p>
</div>

# 12. Limitations and Future Work {#limitations}

## 12.1 Test coverage gaps

- The image's **first-ever boot** path (prebuilt database copied into an empty volume) is not re-executed by the suite; it runs once per fresh volume and would require destroying the current volume to test.
- **Password-policy branches** in the bootstrap are not exercised.
- The destructive `--replace` restore mode is deliberately not automated.
- Legacy containers are inspected for status only; they are not tested.
- The Playwright suite covers seventeen representative flows in installed Chrome; it is not a cross-browser matrix or an exhaustive state machine for every page.
- Restart recovery is proven at the scheduler level — a fresh `BackupScheduler` adopts an in-flight job persisted in SQLite and reconciles it to completion — but not by killing the real console process mid-run.
- API tests cover the duplicate-name, run-now-while-busy and retention-apply-while-busy 409s; the busy state is simulated with a job row rather than a real in-flight Data Pump export.
- Retention apply was verified by unit and API tests against temporary directories, but was **not executed against the live archive**; the live evidence covers preview and a real scheduled backup only.
- The cross-process lock is proven by a test that spawns a real second OS process against the same SQLite file; a full second console instance (two uvicorn processes) has not been run end-to-end.
- Oracle-side observability queries are unit-tested against mocked `oracledb` results only; live verification against a running 26ai instance requires `MONITOR_SCHEMA_PASSWORD` and has not been executed end-to-end (Docker engine was down during implementation). The degraded path — engine stopped — is verified live.

## 12.2 Architectural limitations

- **Single node.** No RAC, Data Guard, failover or horizontal scaling.
- **Console-bound scheduler.** The loop lives in the console process; closing the app stops scheduled backups. `scripts/schedule-task.ps1` can register a per-user Scheduled Task that relaunches the console hidden at logon (with 3 restarts on failure), but it runs only in an interactive session — logoff, shutdown, sleep and a killed console still stop backups, and there is no Windows service or boot-time integration. A cross-process SQLite lock prevents double-firing between workers, but only while the console (or another lock-honoring process) is running.
- **Minimal notifications.** The only alert channel is an optional outbound webhook (`ORACLEDOCK_NOTIFY_WEBHOOK`) carrying job id, kind, status and summary; there is no email, Slack, desktop alert, retry queue or per-event filtering.
- **Retention scope.** Dump retention is checksum-gated; the optional `history_keep` bound prunes restore logs/manifests and finished job rows by count, but audit events (capped at 500 rows) are the only history with a built-in cap rather than an operator bound. File removals go through a `.trash/` quarantine purged after a configurable TTL (`ORACLEDOCK_BACKUP_TRASH`, `ORACLEDOCK_BACKUP_TRASH_DAYS`) unless disabled; finished job rows are still deleted outright since they are database rows, not files. Off-site protection is limited to an operator-configured `ORACLEDOCK_BACKUP_COPY_DIR`: each successful backup replicates the verified `.dmp` and `.sha256` there and re-verifies the copy, but there is no cloud upload, encryption at the copy target or scheduled re-verification of old copies.
- **No encryption at rest** beyond the host's own controls; the named volume is not encrypted by the project.
- **No multi-user access control.** The console is loopback-only and unauthenticated by design.
- **Windows-specific automation.** PowerShell 5.1 and Docker Desktop assumptions limit portability.
- **Bundle size.** The frontend ships a ~1.2 MB JavaScript chunk; code-splitting the editor and charts would improve first paint.
- **Monitoring scope.** The observability center is single-node and pull-based: no metric export (Prometheus/OTel), no alert routing beyond the job webhook, no anomaly detection beyond deterministic thresholds, and Oracle-side collection depends on the opt-in monitor user.
- **Docker latency.** Status and metrics depend on Docker CLI calls; caching hides but does not remove the cost.

## 12.3 Future work

1. Extend the Playwright suite to every page state and a second browser engine.
2. Extend scheduling further: cron expressions, per-schema or per-target schedules, OS-level service integration and richer notification channels (an optional webhook is now in place).
3. Add a read-only replica or Data Guard lab if hardware permits.
4. Add authentication, TLS and CSRF protection before any non-loopback deployment.
5. Code-split the frontend and add performance budgets.
6. Automate a disposable-volume first-boot test in an isolated Compose project.
7. Add signed audit records or append-only storage for stronger non-repudiation.
8. Provide a Linux/macOS wrapper layer with the same script contract.



<div class="section-intro">
<div class="big">13</div>
<p>The platform and console meet the stated objectives within a deliberately bounded scope.</p>
</div>

# 13. Conclusion {#conclusion}

OracleDock Studio demonstrates that a modern Oracle database can be deployed on a constrained developer host with reproducible configuration, durable state, verified recovery and a usable operator surface. The strongest result is not the list of features; it is the chain of evidence. The image is pinned. The volume is the only persistent mount. A marker survives forced container replacement. A Data Pump export restores into an isolated schema with matching counts. Nineteen runtime tests pass in 991.918 seconds. The console builds, passes 120 backend tests, was exercised page by page against the live database, and now passes 17 browser assertions and a read-only preflight.

The console extends the platform without weakening it. It exposes read models, a SELECT-only workbench, typed lifecycle actions and streamed jobs, while keeping Docker, secrets and destructive primitives out of the browser. Its limits are stated plainly: loopback-only, single-node, an in-process scheduler with interval/daily/weekly rules plus an opt-in logon task but no service or boot integration, no authentication. Eleven ADRs and a threat model make those choices and their residual risks reviewable rather than implicit. Those limits are appropriate for the project's scope and are the first items to revisit if the platform grows beyond a local demonstration.

Within that scope, the work is complete: the platform is deployed and verified, the operations surface is delivered and documented, and the remaining artefacts are the report and presentation that communicate the result.



# 14. References {#references}

<ol class="references">
<li>Oracle. <i>Oracle AI Database 26ai Free</i>. <span class="muted">https://www.oracle.com/database/free/</span></li>
<li>Oracle. <i>Oracle Database Documentation Library</i>. <span class="muted">https://docs.oracle.com/en/database/oracle/oracle-database/</span></li>
<li>Oracle. <i>Oracle Container Registry</i>. <span class="muted">https://container-registry.oracle.com/</span></li>
<li>Docker. <i>Compose specification and CLI documentation</i>. <span class="muted">https://docs.docker.com/compose/</span></li>
<li>Oracle. <i>python-oracledb documentation</i>. <span class="muted">https://python-oracledb.readthedocs.io/</span></li>
<li>FastAPI. <i>FastAPI documentation</i>. <span class="muted">https://fastapi.tiangolo.com/</span></li>
<li>React. <i>React documentation</i>. <span class="muted">https://react.dev/</span></li>
<li>sqlglot. <i>SQL parser and transpiler documentation</i>. <span class="muted">https://sqlglot.com/</span></li>
<li>Microsoft. <i>PowerShell 5.1 documentation</i>. <span class="muted">https://learn.microsoft.com/powershell/</span></li>
<li>Oracle. <i>Data Pump utilities</i>. <span class="muted">https://docs.oracle.com/en/database/oracle/oracle-database/</span></li>
</ol>



# Appendix A. Console API Reference {#appendix-api}

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/healthz` | Liveness probe |
| GET | `/api/status` | Container, database, volume, legacy, disk and endpoint |
| GET | `/api/audit?limit=` | Recent audit events |
| GET | `/api/acceptance` | Six acceptance checks and evidence summary |
| GET | `/api/schema/tables` | Catalog tables |
| GET | `/api/schema/tables/{table}` | Columns, constraints and indexes |
| GET | `/api/data/{table}` | Paged and sorted rows |
| GET | `/api/data/{table}/export` | CSV stream |
| POST | `/api/sql` | Guarded SELECT; `max_rows` 1–1000 |
| GET | `/api/sql/history?limit=` | Recent queries |
| POST | `/api/ops/{action}` | Start, stop, restart, recreate |
| GET | `/api/jobs?limit=` | Job list |
| GET | `/api/jobs/{id}` | Job status and streamed output |
| POST | `/api/jobs/{id}/cancel` | Cancel a running job |
| POST | `/api/tests/run` | Safe suite or full gate |
| GET | `/api/backups` | Dumps and restore logs |
| POST | `/api/backups/run` | Data Pump export |
| POST | `/api/backups/restore` | Restore a dump |
| GET | `/api/backups/schedules` | Named schedules + scheduler worker state |
| POST | `/api/backups/schedules` | Create a schedule (interval/daily/weekly rule) |
| PUT | `/api/backups/schedules/{id}` | Update rule, retention, catch-up; 404 unknown |
| DELETE | `/api/backups/schedules/{id}` | Delete a schedule |
| POST | `/api/backups/schedules/{id}/run` | Queue the backup path immediately (409 while busy) |
| POST | `/api/backups/schedules/{id}/skip` | Skip the next occurrence |
| POST | `/api/backups/retention/preview` | Read-only retention plan |
| POST | `/api/backups/retention/apply` | Apply retention after typed `PRUNE` (409 while busy) |
| GET | `/api/backups/logs?name=` | Restore transcript tail |
| GET | `/api/backups/{name}/download` | Dump download |
| GET | `/api/logs?source=&tail=` | Container or restore logs |
| GET | `/api/settings` | Redacted configuration |
| POST | `/api/settings/test-connection` | Live connection probe |

The API is intentionally small. There is no endpoint that accepts a raw Docker command, a filesystem path outside the backup directory, or a SQL statement other than a guarded SELECT. Mutation endpoints validate confirmation tokens server-side and return a job handle rather than blocking on long-running work.

# Appendix B. Repository Inventory {#appendix-repo}

| Path | Contents |
|---|---|
| `compose.yaml` | Digest-pinned Oracle service, volume, network, health check |
| `database/init/` | Bootstrap hook and SQL modules |
| `config/oracle/` | In-container health check |
| `database/scripts/` | Backup, restore and health helpers |
| `scripts/` | PowerShell lifecycle, tests, console launcher, browser suite and preflight |
| `tests/` | 19-test runtime suite and shared helpers |
| `apps/studio/backend/` | FastAPI app, services, scheduler and 120 pytest tests |
| `apps/studio/frontend/` | React SPA, components, pages, Playwright suite and production build |
| `docs/` | Architecture, database, testing, environment, console, ADRs, threat model, report, diagrams and screenshots |
| `docs/evidence/` | Status, test log, browser checks, preflight, redacted inspect/volume JSON, checksums |
| `.github/workflows/validate.yml` | Static CI plus console test/build job |

# Appendix C. Evidence Summary {#appendix-evidence}

```text
Ran 19 tests in 991.918s
OK

[persistence] marker=persistence-09b1e7a423764800afc7882feb37d13c
[persistence] recreating container with --force-recreate ...
test_marker_survives_force_recreate ... ok

[restore] {'target': 'ORACLEDOCK_DEMO_RESTORE',
           'src_rows': '12', 'dst_rows': '12',
           'src_tables': '5', 'dst_tables': '5',
           'log': '.../restore_oracledock_demo_restore_20261116T125047Z.log'}

Console: 120 passed (SQL guard, audit chain/signatures, schedules, retention, API)
Frontend: tsc && vite build passed
Headless UI: nine pages exercised; query 5 rows / 1,920 ms; probe 97 ms
Browser: 17 passed; no lifecycle, backup-apply or restore action executed
Milestone 5: live scheduled backup produced a verified dump; retention preview
showed 2 candidates / 1.25 MB; destructive apply intentionally not run live
Preflight: 12 PASS  1 WARN  0 FAIL; disk headroom below 10 GB guard
```

The evidence is deliberately reproducible from the repository. The test log is text, the inspect and volume files are redacted projections, and the checksums can be recomputed from the dumps. Nothing in the evidence directory contains an Oracle password or a full environment dump.
