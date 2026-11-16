# Installation

## 1. Prerequisites

| Requirement | Minimum | Measured on the target host |
|---|---|---|
| OS | Windows 10/11 + WSL2 | Windows 11 |
| Docker Desktop | 4.30 | 4.52.0 |
| Docker Engine | 24 | 29.0.1 (API 1.52) |
| Compose | v2.20 | v2.40.3-desktop.1 |
| CPU | 4 cores | 8 vCPU |
| RAM (WSL VM) | 3.75 GiB | 3.75 GiB (already the configured ceiling) |
| Free disk on `C:` | **15-20 GB** | ~2.1 GB - **blocking** |
| Python (host) | 3.9 | 3.11.9 |

> **Disk is the gate.** The Oracle image is already cached (13.8 GB layer
> footprint, 38.39 GB `docker_data.vhdx`). First database creation writes
> 3-5 GB of datafiles plus redo/undo, and Docker needs headroom to extract
> layers. Do not start the stack below 15 GB free.

### Check free space

```powershell
Get-PSDrive C | Select-Object Used,Free
```

Free space by deleting unrelated files, moving personal data, or increasing the
virtual disk. `docker system prune` is **forbidden** in this project: it would
destroy the two legacy database containers.

### Docker Desktop settings

- WSL2 backend, at least 4 GB memory (the host only has 3.75 GiB total).
- Do not enable "Resource Saver" while the database is running.
- Keep the default 64 MiB `/dev/shm`; Oracle does not need more here.

## 2. Install

```powershell
Set-Location C:\Users\hp\oracledock-studio

Copy-Item .env.example .env
notepad .env
```

Replace both placeholders:

- `ORACLE_PWD` - SYS/SYSTEM password. 8-30 chars, mixed case, at least one digit.
  Do not use double quotes or newlines.
- `DEMO_SCHEMA_PASSWORD` - 12-30 chars, mixed case + digit, charset
  `A-Z a-z 0-9 . _ # $ @ ! % ^ * ? + -`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## 3. Validate before starting

```powershell
docker compose --env-file .env.example config --quiet
.\scripts\status.ps1
```

`status.ps1` prints disk free, volume existence, container health and the state
of the two legacy containers (read-only).

## 4. First start

```powershell
.\scripts\start.ps1
```

Observed timeline on this hardware (prebuilt database):

| Elapsed | What happens |
|---|---|
| 0-30 s | `docker compose up -d`, volume created and populated from the image |
| 0-2 min | instance startup, listener registration |
| 2-3 min | startup hook synchronises the schema user and applies SQL 01-05 (first start only) |
| ~3 min | healthcheck turns `healthy` (30 s interval, 15 min start period) |

`start.ps1` polls for up to 20 minutes by default:

```powershell
.\scripts\start.ps1 -TimeoutSeconds 2400
```

It refuses to start when:

- Docker is not running (exit 1);
- `.env` is missing or still contains `__CHANGE_ME__` (exit 2);
- the compose file is invalid (exit 2);
- free disk is below 10 GB (exit 5) - override with `-SkipDiskCheck` only after
  reading the audit;
- another container publishes the configured port (exit 3).

## 5. Verify

```powershell
.\scripts\status.ps1
.\scripts\test.ps1
.\scripts\test.ps1 -IncludePersistence
```

Equivalent manual check:

```powershell
docker compose ps
docker compose exec -T oracle-free bash /opt/oracle/scripts/db/healthcheck.sh
docker compose exec -T oracle-free bash -lc "echo 'SELECT COUNT(*) FROM oracledock_demo.employees;' | sqlplus -s / as sysdba"
```

## 6. Stop and restart

```powershell
.\scripts\stop.ps1                 # graceful, keeps container + volume
.\scripts\stop.ps1 -Remove         # removes container, keeps volume
.\scripts\start.ps1                # reuses the existing volume; SQL is skipped
```

The bootstrap runs on every start. On a normal restart it finds the schema
already initialized and skips the SQL modules; `.\scripts\init.ps1` re-applies
the idempotent chain on demand.

## 7. Uninstall

```powershell
.\scripts\stop.ps1 -Remove
docker volume rm oracledock_oracle_data   # DESTROYS ALL DATA - explicit choice only
docker network rm oracledock_net
```

There is intentionally no script that deletes the volume. If you remove it, the
next `start.ps1` repopulates it from the image's prebuilt database and the
startup hook initializes the demo schema again.

## 8. What this project does not touch

- Container `oracle-db` (`c0232c0201d3`)
- Container `funny_mccarthy` (`062b574d0249`)
- Any existing volume or image other than the pinned Oracle Free image

Both legacy containers are stopped (`Exited 137`, not OOM-killed) and hold their
data in writable layers. Starting them is out of scope and would compete for
the same 3.75 GiB of RAM and port 1521.
