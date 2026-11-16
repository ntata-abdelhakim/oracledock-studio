# Environment Audit — OracleDock Studio

**Project:** Design and Deployment of a Containerized Oracle Database Platform Using Docker  
**Phase:** 1 — Environment Audit  
**Audit date:** 2026-11-15 (host local time CET, UTC+1; Docker timestamps below are UTC)  
**Audit mode:** Read-only. No container, image, volume, network, or Compose resource was created, started, stopped, or removed.

---

## 1. Scope and Method

The audit inspected:

- the project repository state;
- the Docker client, engine, and Compose versions;
- Docker Desktop VM resources (CPU, memory, storage);
- the locally cached Oracle Database Free image;
- both pre-existing Oracle containers, including state, mounts, port mappings, restart policy, resource limits, non-secret environment variable **names**, health history, and logs;
- Docker volumes and networks (inventory only);
- host disk capacity and Python tooling.

Command output was filtered so that **no password value was printed**. Only environment variable *names* and non-secret values (`ORACLE_SID`, `ORACLE_BASE`, etc.) were read. Password values, if needed for a later recovery step, remain local to the machine and must never be copied into documentation, commits, or reports.

### Explicitly not performed in this phase

- No existing container was started or stopped.
- No container, image, volume, or network was removed.
- No `docker system prune`, `docker volume prune`, `docker container prune`, or `docker compose down -v` was executed.
- No new Oracle container or volume was created.
- No file inside an existing container was modified.

---

## 2. Host and Docker Environment

| Item | Measured value |
|---|---|
| Operating system | Windows 11 |
| Shell | Windows PowerShell 5.1 |
| Project directory | `C:\Users\hp\oracledock-studio` |
| Docker Desktop | 4.52.0 (210994) |
| Docker client / engine | 29.0.1 / 29.0.1, API 1.52 |
| Docker Compose | v2.40.3-desktop.1 |
| Container runtime | containerd v2.1.5, runc v1.3.3 |
| Docker context | `desktop-linux` (`npipe:////./pipe/dockerDesktopLinuxEngine`) |
| Container OS / architecture | linux / amd64 (`x86_64`) |
| Kernel | 6.18.58.1-microsoft-standard-WSL2 |
| Storage driver | overlayfs (containerd snapshotter) |
| Cgroup | version 2 (`cgroupfs`) |
| Docker VM CPUs | 8 |
| Docker VM memory | 4,024,078,336 bytes = **3.75 GiB** (~4.02 GB) |
| Engine state at audit | 3 containers (all stopped), 5 images |
| Host disk | only `C:` exists; **2.1–2.2 GB free** of ~237 GB |
| Docker data VHDX | `C:\Users\hp\AppData\Local\Docker\wsl\disk\docker_data.vhdx` — 38.39 GB |
| `.wslconfig` | not present (Docker Desktop defaults apply) |
| Host listener on port 1521 | none at audit time |

Docker storage summary (`docker system df`):

| Type | Total | Active | Reclaimable |
|---|---|---|---|
| Images | 27.82 GB | 3 | 27.36 GB |
| Containers | 9.183 GB | 0 | 9.183 GB |
| Local volumes | 7.885 GB | 1 | 7.835 GB |
| Build cache | 0 B | — | 0 B |

> The 27.36 GB "reclaimable" figure is **not** an invitation to prune. It includes resources referenced by stopped containers and by other projects. No pruning will be performed as part of this project.

---

## 3. Repository State

| Item | Value |
|---|---|
| Git repository | initialized |
| Branch | `master` |
| Commits | 0 |
| Working tree | clean |
| Tracked files | 0 |
| Contents | `.git` only |

The project directory is effectively empty. All project files will be created in later phases; nothing can be overwritten or lost at this point.

---

## 4. Oracle Image Assessment

| Property | Value |
|---|---|
| Reference | `container-registry.oracle.com/database/free:latest` |
| Local image ID | `sha256:f988b0c04c4c386cd306a2a914c0d7a9702d83acc31b064a28ad8eb6278a8fba` |
| Repo digest | `container-registry.oracle.com/database/free@sha256:f988b0c04c4c386cd306a2a914c0d7a9702d83acc31b064a28ad8eb6278a8fba` |
| Image created | 2026-07-05T22:08:53Z |
| OS / architecture | linux / amd64 |
| Product version (from logs) | Oracle AI Database **26ai Free**, release **23.26.3.0.0** |
| `Config.Size` (inspect) | 3,708,644,492 bytes ≈ 3.45 GiB — consistent with the "~3.7 GB" the operator observed |
| `docker images` size | 13.8 GB — expanded layer footprint on disk |
| Exposed port | `1521/tcp` |
| `VOLUME` directive | none |
| Built-in health check | yes (see below) |
| Default user | `oracle` (UID 54321) |
| Default command | `/bin/bash -c $SCRIPT_BASE_DIR/$RUN_FILE` |

Image health check (verified from image metadata and from container health history):

```text
Test:         CMD-SHELL "$SCRIPT_BASE_DIR/$CHECK_DB_FILE" >/dev/null || exit 1
Interval:     60 s
Timeout:      30 s
StartPeriod:  300 s
```

Relevant image environment variables (names only, values not disclosed where sensitive):

`ORACLE_PWD`, `ORACLE_SID`, `ORACLE_PDB`, `ORACLE_BASE`, `ORACLE_HOME`, `ORACLE_DOCKER_INSTALL`,
`RUN_AS_ORACLE`, `ENABLE_ARCHIVELOG`, `ENABLE_FORCE_LOGGING`, `AUTO_MEM_CALCULATION`,
`DEMO_APP`, `PWD_FILE`, `USER_SCRIPTS_FILE`, `INSTALL_DIR`, `SCRIPT_BASE_DIR`.

### Suitability conclusion

The image is suitable and already cached, so no download is required.

- Oracle Database Free ignores `ORACLE_SID`/`ORACLE_PDB` for naming: the SID is always `FREE`, the PDB is always `FREEPDB1`, and the listener service is `FREE` / `FREEPDB1`.
- `ORACLE_PWD` is the supported credential variable (SYS, SYSTEM, PDBADMIN).
- Persistent data path is `/opt/oracle/oradata` and must be mounted by the operator; the image declares no `VOLUME`, which is why the existing containers store data in their writable layers.
- Initialization hooks are supported at `/opt/oracle/scripts/setup` (once, after database creation) and `/opt/oracle/scripts/startup` (every container start). Observation in Phase 3: the image contains a prebuilt database (`/opt/oracle/oradata/.FREE.created`), Docker copies it into a fresh volume, so only the `startup` hook ever executes.

**Reproducibility caveat:** the `latest` tag is mutable. The same local image will be pinned by digest in the project to keep builds reproducible. Pinning by digest does not cause a re-download if the image is already present.

---

## 5. Existing Oracle Containers

Both containers use the same cached image and were created on 2026-11-10 within about two minutes of each other.

### 5.1 Inventory

| Property | `oracle-db` | `funny_mccarthy` |
|---|---|---|
| Container ID | `c0232c0201d3` | `062b574d0249` |
| Image | `container-registry.oracle.com/database/free:latest` | same |
| Created | 2026-11-10T00:40:58Z | 2026-11-10T00:42:51Z |
| Last started | 2026-11-15T14:41:13Z | 2026-11-10T00:42:52Z |
| Last finished | 2026-11-15T18:54:49Z | 2026-11-10T01:08:39Z |
| State | `exited` | `exited` |
| Exit code | 137 | 137 |
| `OOMKilled` | **false** | **false** |
| `State.Error` | empty | empty |
| Restart policy | `no` | `no` |
| Host port mapping | `0.0.0.0:1521 -> 1521/tcp` | none |
| Mounts | `[]` (none) | `[]` (none) |
| Memory limit | 0 (unlimited) | 0 (unlimited) |
| CPU limit | none | none |
| `shm_size` | 64 MiB | 64 MiB |
| Privileged | false | false |
| Writable layer size | 4.81 GB (virtual 15 GB) | 4.37 GB (virtual 14.5 GB) |
| Health (last recorded) | `unhealthy` — stale artifact; see 5.3 | not recorded in `State.Health` |
| Network | default `bridge` | default `bridge` |

### 5.2 Non-secret environment values

Both containers have:

```text
ORACLE_SID=FREE
ORACLE_PDB=            (present but empty; ignored by the Free image)
ORACLE_BASE=/opt/oracle
ORACLE_HOME=/opt/oracle/product/26ai/dbhomeFree
ORACLE_DOCKER_INSTALL=true
RUN_AS_ORACLE=true
ENABLE_ARCHIVELOG=true
ENABLE_FORCE_LOGGING=true
AUTO_MEM_CALCULATION=false
DEMO_APP=demoapp.sql
```

`ORACLE_PWD` is set in both containers. Its value was **not** printed and is **not** recorded here. Because the image accepts the password through an environment variable, the value is visible to anyone who can run `docker inspect` on this host; the legacy credentials should be treated as host-local secrets and rotated for the new deployment.

### 5.3 Log evidence — `oracle-db`

Startup completed successfully:

```text
Starting Oracle Net Listener.
Oracle Net Listener started.
Oracle AI Database instance FREE started.
...
Completed: Pluggable database FREEPDB1 opened read write
Completed: ALTER DATABASE OPEN
#########################
DATABASE IS READY TO USE!
#########################
```

The database ran for roughly 4 h 13 min on 2026-11-15 and grew `FREEPDB1/users01.dbf` from 7 MiB to 72 MiB, so user activity/schema changes are likely present (the legacy database must not be assumed empty).

Stop sequence:

```text
Stopping container.
SIGTERM received, shutting down database!
```

Health history confirms the database was healthy until seconds before the stop:

| Probe start (UTC) | Result |
|---|---|
| 2026-11-15T18:50:09Z | exit 0 |
| 2026-11-15T18:51:14Z | exit 0 |
| 2026-11-15T18:52:20Z | exit 0 |
| 2026-11-15T18:53:37Z | exit 0 |
| 2026-11-15T18:54:41Z | exit 137 (probe killed with the container) |

### 5.4 Log evidence — `funny_mccarthy`

```text
Starting Oracle Net Listener.
Oracle Net Listener started.
Oracle AI Database instance FREE started.
DATABASE IS READY TO USE!
...
Completed: Pluggable database FREEPDB1 opened read write
Completed: ALTER DATABASE OPEN
```

Ran for about 26 minutes (2026-11-10 00:42–01:08 UTC), then:

```text
Stopping container.
SIGTERM received, shutting down database!
...
Shutting down ORACLE instance (immediate) (OS id: ...)
Shutdown is initiated by sqlplus@062b574d0249 (TNS V1-V3).
```

---

## 6. Why the Containers Stopped

### Evidence

1. `ExitCode = 137` is `128 + 9`, i.e. the process was terminated by **SIGKILL**.
2. `OOMKilled = false` for both containers, and neither container had a memory limit (`Memory = 0`). Out-of-memory kill is therefore **not** supported by the evidence.
3. Both logs show Docker's stop path: `Stopping container.` followed by `SIGTERM received, shutting down database!`. Oracle began an orderly shutdown.
4. The default Docker stop grace period is 10 seconds. Oracle's shutdown takes longer, so the engine escalated to SIGKILL, producing exit code 137 even though the shutdown was graceful at the start.
5. The last health probe of `oracle-db` succeeded 68 seconds before the container ended; the next probe was killed mid-flight. The container's `unhealthy` flag is a side effect of that killed probe, not evidence of a database fault.
6. No Windows shutdown/restart/power event was logged for the audit date, so an OS power loss or reboot is not the explanation.
7. `State.Error` is empty and no OOM-kill attributes are present.

### Conclusion

The containers were stopped by an **external stop request** — a deliberate `docker stop`/Docker Desktop stop or an engine/Docker Desktop shutdown. The signal path was `SIGTERM` → Oracle shutdown → 10-second timeout → `SIGKILL`. The database did **not** crash on its own, and it was **not** OOM-killed.

The available evidence cannot distinguish between a manual `docker stop` and quitting Docker Desktop; both produce the same signal sequence. The distinction does not affect recovery.

**Design consequence:** the new deployment must set a long `stop_grace_period` (planned: 300 s) so Oracle can shut down cleanly instead of being SIGKILLed.

---

## 7. Data Location and Recovery Assessment

### 7.1 Where the data is

Both containers have an **empty Mounts array**. Their database files therefore live in the containers' writable layers:

- `oracle-db`: 784 changed paths, 27 under `/opt/oracle/oradata`, including
  `/opt/oracle/oradata/FREE/FREEPDB1/system01.dbf`, `sysaux01.dbf`, `temp01.dbf`, `undotbs01.dbf`, `users01.dbf`;
- `funny_mccarthy`: 319 changed paths, 24 under `/opt/oracle/oradata`, same datafile set.

These are **not** Docker volumes. They cannot be attached to a different container, and Docker offers no supported way to promote a writable layer to a volume.

### 7.2 Is the data recoverable?

**In place: yes, with high confidence but not proven.**

- The database was open read-write, the PDB was open read-write, and health checks were passing immediately before the stop.
- Because the instance was terminated with SIGKILL after a partial shutdown, the next start will perform Oracle **instance/crash recovery** from online redo. Committed transactions are protected by redo; uncommitted transactions are rolled back. This is normal Oracle behaviour and is not by itself corruption.
- Corruption cannot be excluded without starting the instance, which was outside the scope of this phase.

**Into a new container or new volume: no, not directly.**

- There is no mount to re-attach.
- The possible migration paths both require starting the legacy container:
  1. **Data Pump logical export** after starting `oracle-db`, then import into the new environment (recommended if the data is needed);
  2. `docker commit` of the container into a new image (not recommended: multi-GB, unsupported as a database migration method, and it still does not protect against volume loss).
- Both paths are currently **blocked by disk headroom** (see Section 8). A Data Pump export needs several GB of free space for the dump and log.

### 7.3 Recommendation

**Preserve, do not migrate by default.**

- Leave `oracle-db` and `funny_mccarthy` stopped and untouched as cold archives.
- Build the academic platform on a **new, dedicated named volume** and a **new container name**.
- Only if the legacy data is actually required: free disk space first, then approve the controlled migration sequence in Section 10.

The project does not need the legacy data: the deliverable is a reproducible deployment with its own initialization scripts. Preserving the containers costs nothing and keeps all options open.

---

## 8. Capacity Assessment

### 8.1 Host disk — critical

| Metric | Value |
|---|---|
| Volumes | `C:` only (no secondary drive) |
| Used / free | 235.15 GB used / **2.12 GB free** (a second reading showed 2.23 GB) |
| Docker data VHDX | 38.39 GB, grows on `C:` |
| Writable layers of the two legacy DBs | 4.81 GB + 4.37 GB |
| Cached Oracle image | 13.8 GB expanded |

A fresh Oracle Free database consumes roughly 4–5 GB of data files (the legacy containers' writable layers are 4.37–4.81 GB), plus redo, archive logs if enabled, and Data Pump working space. Docker also needs room to grow `docker_data.vhdx`.

**Creating a new database volume with 2.1 GB free is not safe.** It risks:

- failure of database creation part-way through;
- VHDX growth failure;
- a full `C:` drive, which can destabilise Windows and Docker Desktop;
- in the worst case, damage to existing Docker data (including the two legacy databases).

**Blocker:** Phase 4 must not start until at least **15–20 GB** is free on `C:`. This is a decision for the operator (see Section 11).

### 8.2 Memory — tight but demonstrated

- Docker VM: **3.75 GiB**, 8 vCPU.
- `AUTO_MEM_CALCULATION=false` makes DBCA size the database at ~2 GB, which is the setting the legacy containers used successfully.
- `oracle-db` stayed healthy for over four hours under that configuration, so one Oracle Free instance is feasible.
- There is no headroom for two simultaneous Oracle instances plus normal desktop load.
- Logs show many `Time drifted forward ...` / `Time stalled ...` warnings and repeated "online redo log writes taking longer than expected" messages. These indicate WSL2 clock drift (typically host sleep/resume) and I/O latency under memory pressure. They are not the cause of the stop, but they will slow startup and can affect stability.

### 8.3 Volumes and networks — do not touch

- **75** local volumes, total 7.885 GB, 1 active. None is named `oracle*`, `free*`, or `oracledock*`.
- Networks present: `bridge`, `docker_default`, `host`, `none`, `smart_promo_recommender_default`, plus Docker's defaults. These belong to other projects.
- The new deployment will create its **own** explicitly named volume and bridge network. No existing volume or network will be reused, renamed, or removed.

---

## 9. Problems Discovered

| # | Severity | Problem | Impact | Mitigation |
|---|---|---|---|---|
| P1 | **Critical** | Only 2.1–2.2 GB free on `C:` | New Oracle DB cannot be created safely; risk to existing Docker data | Free 15–20 GB before Phase 4; operator decision |
| P2 | **High** | Legacy DBs have no named volume; data lives in writable layers | `docker rm`, `container prune`, `system prune`, or Docker Desktop cleanup destroys them permanently | Keep containers stopped and untouched; add them to a "do not delete" list; no prune commands |
| P3 | **High** | Exit 137 despite `OOMKilled=false`; Oracle was SIGKILLed after a 10 s stop timeout | Unclean shutdown; instance recovery on next start; repeat risk in the new platform | `stop_grace_period: 300s` in Compose; stop via `docker compose stop` |
| P4 | **High** | Legacy `ORACLE_PWD` is exposed through container environment (`docker inspect`) | Credential exposure to anyone with local Docker access | Treat as local secret; rotate for the new platform; bind the new port to `127.0.0.1` by default; never log it |
| P5 | **Medium** | Image tag `latest` is mutable | A future pull could change the platform under the project | Pin the digest `sha256:f988b0...`; no re-download needed |
| P6 | **Medium** | 3.75 GiB VM memory; clock-drift and redo-latency warnings in logs | Slow startup; possible instability under load | One DB only; `AUTO_MEM_CALCULATION=false`; avoid host sleep; expect 10–15 min first boot |
| P7 | **Medium** | Host port 1521 was claimed by `oracle-db` | Starting the legacy container while the project DB runs causes a bind conflict | Keep legacy containers stopped; preflight check in `start.ps1` |
| P8 | **Medium** | Docker Desktop update/cleanup can delete stopped containers | Silent, irreversible loss of both legacy databases | Do not run Docker Desktop "Clean / Purge data"; back up any needed data first |
| P9 | **Low** | Empty Git repository with no `.gitignore` yet | Risk of committing `.env` or dumps in later phases | `.gitignore` and CI secret scan planned in Phase 3/10 |
| P10 | **Info** | Python 3.11.9 and pip are installed; `python-oracledb` is not | Test suite needs one dependency; no Oracle client on host | Install `oracledb` in a virtual environment; thin mode needs no Oracle client |
| P11 | **Info** | 5 images, 75 volumes, 3 stopped containers | Irrelevant resources could be accidentally pruned | Explicit allowlist of project resources; no prune commands; dedicated names |

---

## 10. Recovery Recommendations (if legacy data is ever needed)

Only with explicit operator approval, and only after disk space is available:

1. **Do not delete** `oracle-db` or `funny_mccarthy`.
2. Free at least 15–20 GB on `C:`.
3. Start **only** `oracle-db` (never both): `docker start oracle-db`, then wait for the container health check to report `healthy` and confirm `DATABASE IS READY TO USE!` is followed by a successful open in `docker logs`.
4. Check for corruption/recovery messages in the alert log; confirm `FREEPDB1` is `READ WRITE`.
5. Run a **Data Pump** schema export to a path inside the container, then `docker cp` the dump to the host (or bind-mount a host directory for a purpose-built helper container; do not modify the legacy container's mounts).
6. Stop with a long grace period: `docker stop -t 300 oracle-db`. Confirm the log shows a clean shutdown before the process ends.
7. Import only into a separate target schema in the new platform; never overwrite the project's demo schema during a migration.
8. Record the export file hash and keep the dump out of Git.

Known blockers for this procedure today: **disk space** (Section 8.1). No migration will be attempted in the current state.

---

## 11. Proposed Architecture (summary)

Full design: [`docs/ARCHITECTURE.md`](ARCHITECTURE.md).

- **One Compose project**, one Oracle service, one container: `oracledock-oracle`.
- **Official Oracle 26ai Free image**, pinned by digest, no new pull.
- **Dedicated named volume** `oracledock_oracle_data` mounted at `/opt/oracle/oradata`.
- **Dedicated bridge network** `oracledock_net`; no reuse of existing networks.
- **Port** `127.0.0.1:1521 -> 1521/tcp` by default (configurable bind address and port).
- **Credentials** from `.env` (gitignored) via `.env.example` placeholders.
- **SQL initialization** mounted read-only at `/opt/oracle/scripts/startup`, with an idempotent bootstrap that synchronises the schema user on every start and applies numbered SQL files once.
- **Health check** from `config/oracle/healthcheck.sh`: instance open, `FREEPDB1` open read-write, listener up, `SELECT 1 FROM dual`.
- **`restart: unless-stopped`** and **`stop_grace_period: 300s`**.
- **Backups**: Data Pump logical export into `./backups` (gitignored), restore verified in a separate schema.
- **Tests**: Python 3.11 + `python-oracledb` thin mode (no Oracle client on the host).
- **PowerShell 5.1 scripts** for start/stop/status/logs/test/backup with meaningful exit codes.

> **Implementation note (Phase 2-3):** the image ships a prebuilt database, so
> the `setup` hook never fires; only `00_bootstrap.sh` is mounted into
> `/opt/oracle/scripts/startup` and the SQL modules live at `/opt/oracle/initdb`.
> See [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) section 6.1.

Legacy containers remain stopped, untouched, and outside the Compose project.

---

## 12. Safe Implementation Plan (phases 2–12)

| Gate | Work | Docker changes | Approval needed |
|---|---|---|---|
| **0 (now)** | Audit complete; this document and `ARCHITECTURE.md` | none | Approve audit and disk remediation |
| **1** | Scaffold project: `compose.yaml`, `.env.example`, `.gitignore`, SQL, tests, PowerShell scripts, docs skeleton; validate config with `docker compose config` | none (validation only) | No |
| **2** | Create the project's named volume and container with `docker compose up -d` | **new** volume + container only | **Yes** |
| **3** | Wait for health; run connection, initialization, and persistence tests (`--force-recreate` of the project container only) | recreate **project** container only | **Yes** (persistence test) |
| **4** | Backup test; restore into a separate schema; document results | temporary schema in project DB | **Yes** |
| **5** | CI workflow, final validation, README completion, optional UI evaluation | none | No |
| **6** | Git commit/push | none | **Yes** (explicit request only) |

Hard prohibitions that remain in force for the whole project:

```text
docker system prune            docker system prune -a
docker volume prune            docker container prune
docker rm                      docker volume rm
docker compose down -v         docker compose down --volumes
Docker Desktop "Clean / Purge data" or factory reset
```

---

## 13. Decisions Requiring Operator Approval

1. **Disk remediation (blocking).** How to obtain ≥15–20 GB free on `C:`. Options: free Windows files/other applications; remove *unused* Docker resources (each removal listed and approved individually); enlarge the disk. No action will be taken without approval.
2. **Legacy data.** Confirm the recommended approach: keep `oracle-db` and `funny_mccarthy` stopped and untouched; do **not** migrate their data for this project. (Alternative: controlled Data Pump migration after disk remediation.)
3. **New resource names.** `oracledock-oracle` (container), `oracledock_oracle_data` (volume), `oracledock_net` (network), Compose project `oracledock-studio`. Confirm no conflict is expected with other projects.
4. **Host exposure.** Bind port 1521 to `127.0.0.1` by default (recommended) rather than all interfaces. Confirm.
5. **Image pinning.** Pin the existing image by digest for reproducibility. Confirm.
6. **Persistence test.** Approve `docker compose up -d --force-recreate` on the **project** container only, preserving the named volume. The legacy containers are never involved.
7. **Test dependency.** Approve `pip install oracledb` into a local virtual environment for the Python tests (thin mode, no Oracle client installed on the host).
8. **Optional UI.** Deferred until the infrastructure and tests pass; it will be proposed separately, not assumed.

---

## 14. Audit Limitations

- Recoverability of the legacy databases is assessed from logs, health history, and filesystem metadata; it is **not** proven by starting them (out of scope in this phase).
- The identity of the stop issuer (manual stop vs Docker Desktop quit) cannot be determined from retained events.
- No performance measurements were taken; no test results are claimed in this document.
- Memory and disk figures are point-in-time observations and may fluctuate with host activity.

---

## Appendix A — Read-Only Commands Used

| Purpose | Command (values filtered) |
|---|---|
| Versions | `docker version`, `docker compose version`, `docker info` |
| Containers/images | `docker ps -a`, `docker images`, `docker ps -a --size` |
| Storage | `docker system df` |
| Container config | `docker inspect <name>` (non-secret fields; env names only) |
| Logs | `docker logs --tail N <name>` |
| Health | `docker inspect --format '{{json .State.Health}}' <name>` |
| Changed paths | `docker diff <name>` |
| Volume/network inventory | `docker volume ls`, `docker network ls` |
| Host capacity | `Get-PSDrive`, `Get-ChildItem` on Docker VHDX paths |
| Tooling | `Get-Command python`, `python --version`, pipe `--version` |

No write operation against Docker was executed during this audit.
