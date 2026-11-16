# Testing

## Test matrix

| Suite | Asserts | Default | Mutates state |
|---|---|---|---|
| `test_database_connection.py` | DSN reachability, demo identity, PDB context, version >= 23, container healthy, port bound to loopback | runs | no |
| `test_initialization.py` | 5 tables, >= 5 PKs / FKs, >= 5 indexes, seed counts, joins, `&` literal, tablespace, manager hierarchy, `PERSISTENCE_LOG` insert | runs | temporary rows only |
| `test_persistence.py` | `/opt/oracle/oradata` is the named volume; marker survives `--force-recreate`; container ID changes; volume still exists | opt-in | recreates container |
| `test_backup_restore.py` | export succeeds and is non-empty; import into `_RESTORE` matches source row counts | opt-in | writes dump, adds schema |

Not covered (documented gaps):

- The image's *first-ever boot* path (prebuilt database copied into an empty
  volume) runs once per fresh volume and is not re-executed by the suite.
- Password-policy branches in the bootstrap are not exercised by tests.
- `--replace` restore mode is intentionally not automated (destructive).
- Legacy containers are not tested.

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
| `hygiene` | no tracked `.env`/`.dmp`, no real passwords, LF endings, required files |

Runtime tests are executed locally against the real database; CI cannot afford
a 13.8 GB image pull and a 15-minute database creation.

## Adding tests

- Put database helpers in `tests/db_helpers.py`; keep suites independent.
- Gate state-changing suites behind an `ORACLEDOCK_*` flag and document them
  here and in the README table.
- Never hard-code credentials or schema names; use `db_helpers` constants.
- Assert on catalog views the demo user can actually read (`USER_*`).
