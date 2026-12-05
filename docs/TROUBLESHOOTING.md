# Troubleshooting

Always start here:

```powershell
.\scripts\status.ps1
.\scripts\logs.ps1 -Tail 200
docker inspect oracledock-oracle --format '{{json .State}}'
```

## Container exits with code 137

**Meaning:** SIGKILL. On this host the two legacy containers show `137` with
`OOMKilled=false`, which means an external stop (SIGTERM) followed by the 10 s
default grace period expiring - not a crash and not the OOM killer.

**Prevention:** this project sets `stop_grace_period: 5m` and always stops via
`.\scripts\stop.ps1` (`docker compose stop`), which honours it. Avoid
`docker stop -t 10`, Docker Desktop "Quit" during writes, and Ctrl+C in the
middle of `compose up`.

**Diagnose:**

```powershell
docker inspect oracledock-oracle --format '{{.State.ExitCode}} {{.State.OOMKilled}} {{.State.StartedAt}} {{.State.FinishedAt}}'
```

If `OOMKilled=true`, see the next section.

## Out of memory

The WSL VM has ~3.75 GiB. Oracle Free expects ~2 GiB for itself. Symptoms:
container restarts, `ORA-27102: out of memory`, `ORA-00845`, kernel OOM logs.

1. Confirm no second Oracle container is running:
   `docker ps --filter ancestor=container-registry.oracle.com/database/free`
2. Check `docker stats --no-stream`.
3. `AUTO_MEM_CALCULATION=false` is already set; if needed, lower targets:
   ```sql
   ALTER SYSTEM SET sga_target = 1200M SCOPE=SPFILE;
   ALTER SYSTEM SET pga_aggregate_target = 400M SCOPE=SPFILE;
   ```
   then `.\scripts\stop.ps1` + `.\scripts\start.ps1`.
4. Do not add `mem_limit` below Oracle's own sizing.
5. Increase Docker Desktop's memory only if the host physically has more.

## Port 1521 already in use

```powershell
Get-NetTCPConnection -LocalPort 1521 -State Listen
docker ps --filter publish=1521 --format '{{.Names}}'
```

`start.ps1` refuses to start (exit 3) when another container publishes the
port. The legacy `oracle-db` container is stopped, so it does not conflict. Do
not stop/remove other containers to free the port without explicit approval;
change `ORACLE_PORT` in `.env` instead.

## Health stays `starting`, then `unhealthy`

Observed with the prebuilt database: instance start takes about 2 minutes; the
bootstrap then runs on every start and skips SQL once initialized. The
healthcheck (30 s interval, 15 min start period) requires:

1. `v$database.open_mode = READ WRITE`
2. `v$pdbs.open_mode = READ WRITE` for `FREEPDB1`
3. `SELECT 1 FROM dual` as SYSDBA
4. listener advertising `Service "FREEPDB1" has ...`

Check which one fails:

```powershell
docker compose exec -T oracle-free bash /opt/oracle/scripts/db/healthcheck.sh
docker compose exec -T oracle-free bash -lc 'lsnrctl status'
```

If the PDB is `MOUNTED`, the instance is still recovering or the datafiles are
inaccessible (usually a volume permission issue).

## Bootstrap failed (`[oracledock-init] ERROR`)

```powershell
.\scripts\logs.ps1 -Tail 300 | Select-String 'oracledock-init'
```

| Message | Cause | Fix |
|---|---|---|
| `DEMO_SCHEMA_PASSWORD is not set` | `.env` not loaded into the container | recreate the container after fixing `.env` |
| `must be 12-30 characters` / `contains a character outside` | password policy | choose a compliant password |
| `sqlplus not found` | unexpected image layout | verify `ORACLE_HOME` |
| `database did not become available` | instance never opened | check instance alert log in container logs |
| `schema user provisioning failed` | DDL error, usually password quoting | inspect the printed ORA- error |
| `SQL module 0X_*.sql failed` | SQL error | fix the module, then `.\scripts\init.ps1` |

After fixing, re-run the idempotent chain:

```powershell
.\scripts\init.ps1
```

On a **new** volume the bootstrap runs automatically; on an existing volume it
does not, which is why `init.ps1` exists.

## `ORA-01017: invalid username/password`

`.env` and the database disagree, usually after editing `.env` on an existing
volume. Re-sync the demo user:

```powershell
.\scripts\init.ps1
```

For `SYSTEM`, use SQL*Plus inside the container:

```powershell
docker compose exec -T oracle-free bash -lc "sqlplus -s / as sysdba <<'SQL'
ALTER SESSION SET CONTAINER = FREEPDB1;
ALTER USER system IDENTIFIED BY \"<new-password>\";
SQL"
```

Then update `ORACLE_PWD` in `.env`. The image does not re-apply `ORACLE_PWD` to
an already-created database.

## `ORA-00942: table or view does not exist` in tests

Either initialization did not finish, or you are querying a `V$` view the demo
user cannot read. `tests/db_helpers.py` connects as `ORACLEDOCK_DEMO`; only
`USER_*` catalog views and its own objects are guaranteed. Fix initialization
first:

```powershell
.\scripts\init.ps1
.\scripts\test.ps1
```

## Bind mount not writable (backup fails)

Symptom: `backup: backup directory /opt/oracle/backups is not writable by the oracle user`.

```powershell
docker compose exec -T oracle-free bash -lc 'id; ls -ld /opt/oracle/backups; touch /opt/oracle/backups/.probe && rm /opt/oracle/backups/.probe'
```

Docker Desktop normally maps Windows folders as world-writable. If it does not,
check antivirus/controlled-folder-access rules for the project directory.

## Data Pump failures

| Error | Likely cause |
|---|---|
| `ORA-39002`, `ORA-39070` | directory object path wrong or not accessible |
| `ORA-39087` | dump name invalid or directory missing |
| `ORA-31631` | `SYSTEM` lacks Data Pump privileges in the PDB |
| `ORA-39165` | schema not found in the connected container (wrong PDB) |
| `ORA-39006` | `ORACLE_PWD` contains an unsupported character (quote/newline) |
| `ORA-31684` | `USER already exists`: the restore script pre-creates the target schema, so the import parfile must keep `exclude=user` |

The scripts always print the Data Pump log path. Inspect it in `.\backups`.

## `restore: could not parse verification output`

In SQL*Plus 23.26 (the 26ai Free image), `ALTER SESSION SET CONTAINER` executed
**after** `SET SERVEROUTPUT ON` silently disables DBMS_OUTPUT: the verification
block runs, but its `SRC_ROWS=...` lines never print. Run the container switch
before enabling server output:

```sql
ALTER SESSION SET CONTAINER = FREEPDB1;
SET SERVEROUTPUT ON SIZE UNLIMITED;
```

## Restore reports a row-count mismatch

The manifest compares each table's restored row count with the count Data Pump
recorded for that dump. A mismatch means the import did not insert everything
the dump contained (for example, a failed or partial import). Inspect the
manifest and the Data Pump log, then retry; the target schema is refreshed with
`table_exists_action=replace`, so a stale previous restore is not the cause.

```powershell
.\scripts\backup.ps1
.\scripts\restore.ps1
```

If a previous `ORACLEDOCK_DEMO_RESTORE` schema exists with stale objects, drop
it **only with explicit approval**:

```sql
DROP USER oracledock_demo_restore CASCADE;
```

## Docker Desktop / WSL problems

```powershell
wsl --list --verbose
wsl --status
```

- Only `docker-desktop` should exist; it must be `Running`, version 2.
- `wsl --shutdown` then restart Docker Desktop fixes most stuck states.
- Never run Docker Desktop "Clean / Purge data": it destroys the legacy
  containers and all volumes.
- Never run `docker system prune`, `docker volume prune` or `docker compose down -v`.

## Disk full

```powershell
Get-PSDrive C | Select-Object Used,Free
docker system df
```

`docker system df` is read-only and safe. Reclaim space by deleting personal
files or unrelated build caches - not by pruning Docker objects. The project
needs 15-20 GB free before deployment.

## `docker compose config` errors

- `required variable ... is missing a value`: `.env` is missing or the variable
  is empty. Start from `.env.example`.
- `services.oracle-free.ports ... invalid`: `ORACLE_PORT` must be an integer.
- `no such file or directory` for bind mounts: run Compose from the project
  root (the scripts do).

## Shell scripts fail with `\r` or `bad interpreter`

The `.sh` and `.sql` files must use LF. `.gitattributes` enforces this in Git;
if a Windows editor rewrote them:

```powershell
# from Git Bash / WSL
sed -i 's/\r$//' database/init/00_bootstrap.sh config/oracle/healthcheck.sh database/scripts/*.sh
```

CI fails on CRLF in shell/SQL files.

## Collecting a support bundle

```powershell
New-Item -ItemType Directory -Force docs\evidence | Out-Null
docker inspect oracledock-oracle            | Out-File docs\evidence\inspect.json
docker compose config                       | Out-File docs\evidence\compose-resolved.yaml
docker compose logs --tail 500 oracle-free  | Out-File docs\evidence\container.log
.\scripts\status.ps1                        | Out-File docs\evidence\status.txt
```

Review `compose-resolved.yaml` for secrets before sharing: it resolves `.env`
interpolation, including passwords.
