# Configuration

## Environment variables

`.env` is read by Compose (interpolation) and by the host scripts. It is
git-ignored; `.env.example` is the documented template.

| Variable | Required | Default | Consumed by | Purpose |
|---|---|---|---|---|
| `ORACLE_PWD` | yes | - | Oracle image | SYS/SYSTEM/PBDADMIN password |
| `DEMO_SCHEMA_PASSWORD` | yes | - | image + bootstrap + tests | `ORACLEDOCK_DEMO` password |
| `ORACLE_BIND_HOST` | no | `127.0.0.1` | compose port mapping | Host interface for the listener |
| `ORACLE_PORT` | no | `1521` | compose + tests + scripts | Host port |
| `ORACLE_CHARACTERSET` | no | `AL32UTF8` | Oracle image (create time) | Database character set |
| `ORACLE_HOST` | no | `127.0.0.1` | tests | Host for the test client |
| `ORACLE_SERVICE` | no | `FREEPDB1` | tests | Service name for the test DSN |
| `DEMO_SCHEMA` | no | `ORACLEDOCK_DEMO` | bootstrap + tests | Schema identifier |

Only `ORACLE_PWD`, `DEMO_SCHEMA_PASSWORD`, `DEMO_SCHEMA`, `ORACLE_CHARACTERSET`
and `AUTO_MEM_CALCULATION` are injected into the container. Everything else is
host-side.

### Password rules

- `ORACLE_PWD`: 8-30 chars, at least one uppercase, one lowercase, one digit
  (image policy). No double quotes or newlines (Data Pump parfiles).
- `DEMO_SCHEMA_PASSWORD`: 12-30 chars, mixed case + digit, charset
  `A-Z a-z 0-9 . _ # $ @ ! % ^ * ? + -`. Enforced by `00_bootstrap.sh` before
  any SQL runs, because the value is embedded in a quoted DDL statement.

### Changing passwords later

```powershell
docker compose exec -T oracle-free bash -lc "sqlplus -s / as sysdba <<'SQL'
ALTER SESSION SET CONTAINER = FREEPDB1;
ALTER USER ORACLEDOCK_DEMO IDENTIFIED BY \"<new-password>\";
SQL"
```

Then update `.env`. `.\scripts\init.ps1` re-syncs the demo password from
`DEMO_SCHEMA_PASSWORD` automatically. `ORACLE_PWD` changes are not re-applied to
an existing database by the image; use `ALTER USER` manually.

## Compose settings

| Setting | Value | Why |
|---|---|---|
| `name` | `oracledock-studio` | Stable project/network/volume namespace |
| `image` | `...database/free@sha256:f988b0c0...` | Reproducibility; no floating tag |
| `container_name` | `oracledock-oracle` | Predictable scripts and `docker inspect` |
| `restart` | `unless-stopped` | Survives Docker Desktop restarts |
| `stop_grace_period` | `5m` | Oracle needs > 10 s; prevents exit 137 |
| `ports` | `127.0.0.1:1521:1521` | Loopback only; no LAN exposure |
| `AUTO_MEM_CALCULATION` | `false` | 3.75 GiB VM; keep SGA/PGA predictable |
| `ORACLE_CHARACTERSET` | `AL32UTF8` | UTF-8, only applied at creation |
| `ulimits.nofile` | `1024:65536` | Matches Oracle's recommended soft/hard split |
| `healthcheck.interval` | `30s` | Cheap SQL probe |
| `healthcheck.start_period` | `15m` | First database creation is slow |
| `healthcheck.retries` | `5` | ~2.5 min of failures before `unhealthy` |
| `networks` | `oracledock_net` | Private bridge, no external services |

### Memory notes

The image defaults to automatic SGA/PGA sizing, which historically overshoots
small WSL VMs and triggers the OOM killer. With `AUTO_MEM_CALCULATION=false`
Oracle picks a conservative budget (~1.5 GiB SGA on a 4 GiB host). If the
container is later OOM-killed, lower `sga_target`/`pga_aggregate_target` with
`ALTER SYSTEM` and persist with `ALTER SYSTEM ... SCOPE=SPFILE` + restart.

No `mem_limit` is set: cgroup limits below Oracle's own calculations cause
startup failures.

## Mounts

| Host path | Container path | Mode | Purpose |
|---|---|---|---|
| `oracledock_oracle_data` (volume) | `/opt/oracle/oradata` | rw | **All database state** |
| `./database/init/00_bootstrap.sh` | `/opt/oracle/scripts/startup/00_bootstrap.sh` | ro | Schema bootstrap (sourced on every start) |
| `./database/init/sql` | `/opt/oracle/initdb` | ro | Ordered SQL modules 01-05 |
| `./config/oracle` | `/opt/oracle/scripts/healthcheck` | ro | Container health probe |
| `./database/scripts` | `/opt/oracle/scripts/db` | ro | backup/restore/health helpers |
| `./backups` | `/opt/oracle/backups` | rw | Data Pump dump + log output |

The image ships a prebuilt database in `/opt/oracle/oradata`, which Docker copies
into a new named volume. A database therefore always exists, the image's
first-creation `setup` hook never runs, and the `startup` hook (executed on every
container start) is the reliable initialization point. The bootstrap skips the
SQL modules once `PERSISTENCE_LOG` exists; `FORCE_INIT=1` re-applies them
(`scripts/init.ps1`).

Why `sql/` is **not** mounted beside the bootstrap:

- the image's `runUserScripts.sh` iterates its target directory non-recursively
  and executes top-level `*.sql` as SYSDBA;
- running 01-05 there would bypass the bootstrap's ordering and guards;
- keeping SQL in `/opt/oracle/initdb` makes the bootstrap the single control
  point and keeps the mount read-only.

The bootstrap file is mounted individually (not the whole `database/init`
directory) for the same reason.

## Host-side test variables

| Variable | Default | Effect |
|---|---|---|
| `ORACLEDOCK_RUN_PERSISTENCE` | `0` | Enables `--force-recreate` test |
| `ORACLEDOCK_RUN_BACKUP_TESTS` | `0` | Enables export/import test |
| `ORACLEDOCK_TEST_TIMEOUT` | `1200` | Seconds for health waits |
| `ORACLEDOCK_CONTAINER` | `oracledock-oracle` | Container under test |
| `ORACLEDOCK_VOLUME` | `oracledock_oracle_data` | Volume under test |

`scripts/test.ps1` sets these explicitly, so a stale value in your shell cannot
accidentally enable the state-changing suites. It also loads `.env` into the
process environment (without overwriting existing variables).

## Ports and networking

- Only `1521/tcp` is published, on loopback.
- `oracledock_net` is a private bridge; the container does not need outbound
  network access after the image is pulled.
- To expose the database on a LAN (not recommended), change
  `ORACLE_BIND_HOST=0.0.0.0` and add firewall rules. SQL*Net is unencrypted by
  default; do not do this on an untrusted network.

## Time zone and locale

Oracle inherits `TZ` from the container environment. The image uses UTC.
`created_at` columns are `TIMESTAMP WITH TIME ZONE` / `SYSTIMESTAMP`, so values
are unambiguous regardless of host locale.

## Configuration validation

```powershell
docker compose --env-file .env.example config --quiet
docker compose config | Select-String 'image|ports|volumes' -Context 0,2
```

`config --quiet` resolves interpolation and schema-checks the file without
creating anything. CI runs the same command.
