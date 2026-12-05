# Backup and restore

## Design

- **Logical** backups with Oracle Data Pump (`expdp` / `impdp`), executed
  **inside** the container. No Oracle Client is required on the host.
- Dump files and logs land directly in the `./backups` bind mount
  (`/opt/oracle/backups` in the container).
- The administrative password is written to a `0600` parfile that exists only
  for the duration of the command; it never appears in `argv`, output or logs.
- A SHA-256 checksum is stored next to every dump.
- Exports use `flashback_time=systimestamp` for a transactionally consistent
  image without putting a tablespace in backup mode.
- Restores default to a **separate schema**; overwriting live data requires an
  explicit flag plus typed confirmation.

## Backup

```powershell
.\scripts\backup.ps1
```

Steps performed by `database/scripts/backup.sh`:

1. verify `sqlplus`, `expdp`, `ORACLE_PWD` (presence and safe charset) and that
   `./backups` is writable by the `oracle` user;
2. create/replace directory object `ORACLEDOCK_BACKUP`;
3. export schema `ORACLEDOCK_DEMO` with a timestamped dump/log name;
4. fail unless the process exits 0, the dump is non-empty and the log says
   `successfully completed`;
5. write `<dump>.sha256` and print a machine-readable summary:

```
BACKUP_OK dump=/opt/oracle/backups/oracledock_demo_20261115T101500Z.dmp bytes=184320 log=...
```

### Artifacts

| File | Purpose |
|---|---|
| `backups/oracledock_demo_<UTC>.dmp` | Data Pump export (binary) |
| `backups/oracledock_demo_<UTC>.log` | Data Pump job log |
| `backups/oracledock_demo_<UTC>.dmp.sha256` | Integrity checksum |

`backups/*` is git-ignored except `.gitkeep`. Dumps contain business data and
must never be committed.

### Consistency window

`flashback_time=systimestamp` asks Data Pump to read the database as of the job
start. It requires undo retention to cover the export duration; for the small
demo schema this is always true.

## Restore

```powershell
# newest dump -> ORACLEDOCK_DEMO_RESTORE (safe)
.\scripts\restore.ps1

# specific dump
.\scripts\restore.ps1 -DumpFile oracledock_demo_20261115T101500Z.dmp

# overwrite the live schema (destructive, typed confirmation)
.\scripts\restore.ps1 -ReplaceLiveSchema
```

Behaviour:

| Mode | Target schema | `table_exists_action` | Live data |
|---|---|---|---|
| default | `ORACLEDOCK_DEMO_RESTORE` | `replace` | untouched |
| `-ReplaceLiveSchema` | `ORACLEDOCK_DEMO` | `replace` | overwritten |

`replace` is always used, because `skip` would turn a second restore into a
no-op: the target schema is refreshed, but pre-existing tables would be left
alone and would no longer prove the dump's contents. On the default path the
target is the separate verification schema, so the live schema is still
untouched.

The restore script:

1. resolves the newest dump (or validates the supplied file is under
   `/opt/oracle/backups`);
2. creates or refreshes the target schema with a random throw-away password and
   unlimited quota on `ORACLEDOCK_DATA` (falls back to `USERS`);
3. imports with `remap_schema` when the target differs from the source and
   `exclude=user`, because the dump also contains the schema's `CREATE USER`
   object; importing it again would abort with `ORA-31684`;
4. reads the dump's own per-table row counts from the Data Pump import log,
   counts every table in the target schema, compares each table, and writes a
   manifest next to the log (`restore_*.manifest.json`);
5. prints a machine-readable summary, then the full proof:

```
RESTORE_PROOF {"format":"oracledock-restore-manifest/1","ok":true,...}
RESTORE_OK target=ORACLEDOCK_DEMO_RESTORE src_rows=12 dst_rows=12 src_tables=5 dst_tables=5 log=... manifest=...
```

Exit code is non-zero on any failure, including a missing table, an unexpected
table, or a per-table row-count mismatch. The failure branch still writes the
manifest first, so the console can show exactly which table failed.

The console re-verifies every dump's SHA-256 sidecar on read (results are
cached by path, size, mtime and expected digest) and shows each backup job's
structured result: dump name, byte size, recorded checksum, duration, exit code
and timeout state.

## Verification

```powershell
# inside the container, as SYSDBA
docker compose exec -T oracle-free bash -lc "sqlplus -s / as sysdba <<'SQL'
ALTER SESSION SET CONTAINER = FREEPDB1;
SELECT COUNT(*) FROM oracledock_demo_restore.employees;
SELECT COUNT(*) FROM oracledock_demo_restore.projects;
SQL"
```

The automated equivalent is `tests/test_backup_restore.py`
(`.\scripts\test.ps1 -IncludeBackupRestore`).

## Recovery scenarios

| Scenario | Procedure |
|---|---|
| Accidental row deletion in demo schema | Restore the dump into `_RESTORE`, compare, then `-ReplaceLiveSchema` |
| Corrupt tablespace | Stop, restore the volume from a host-level copy (not provided), or recreate and import the last dump |
| Lost container (`compose down`) | `start.ps1` reuses the volume; data intact |
| Lost volume | Create a new database, run the latest dump into the fresh schema |
| Host disk failure | Dumps in `./backups` plus an off-machine copy (manual) |

## Retention

No automatic rotation. Recommended manual policy for coursework:

1. keep the latest 3 dumps;
2. keep one dump per submission milestone;
3. copy milestones off-machine;
4. never delete the `.sha256` files before the dumps.

## Integrity check

```powershell
Get-Content .\backups\<dump>.sha256
Get-FileHash .\backups\<dump>.dmp -Algorithm SHA256
```

The hash printed by `Get-FileHash` must equal the one in the `.sha256` file.

## Limitations

- Logical only: no block-level recovery, no point-in-time recovery, no RMAN.
- Dumps are plain (not encrypted); protect the `backups` folder accordingly.
- Data Pump uses `SYSTEM` inside the PDB; if that account's Data Pump roles are
  ever revoked, exports will fail with `ORA-31631`/`ORA-39165`.
- The scripts have passed shell syntax review but not a live run yet (disk gate).
