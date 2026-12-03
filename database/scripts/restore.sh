#!/usr/bin/env bash
# OracleDock Studio - logical restore of a Data Pump dump.
#
# Runs INSIDE the Oracle container:
#   docker compose exec -T oracle-free bash /opt/oracle/scripts/db/restore.sh [dump] [--replace]
#
# Default behaviour is NON-DESTRUCTIVE: the export of ORACLEDOCK_DEMO is
# remapped into a separate schema (ORACLEDOCK_DEMO_RESTORE by default), so
# the live demonstration data is never touched.
#
# --replace overwrites the live schema and must be requested explicitly
# (the PowerShell wrapper asks for confirmation before passing this flag).
#
# Exit codes: 0 success, 1 failure, 2 usage error.
set -euo pipefail

ORACLE_SID="${ORACLE_SID:-FREE}"
ORACLE_HOME="${ORACLE_HOME:-/opt/oracle/product/26ai/dbhomeFree}"
PDB_NAME="${ORACLE_PDB:-FREEPDB1}"
BACKUP_DIR="${BACKUP_DIR:-/opt/oracle/backups}"
SOURCE_SCHEMA="${SCHEMA:-ORACLEDOCK_DEMO}"
TARGET_SCHEMA="${TARGET_SCHEMA:-}"
export ORACLE_SID ORACLE_HOME

SQLPLUS="${ORACLE_HOME}/bin/sqlplus"
IMPDP="${ORACLE_HOME}/bin/impdp"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TMP_PARFILE=""
TMP_SQL=""
REPLACE=0
DUMP_ARG=""

die() { echo "restore: $*" >&2; exit 1; }
usage() {
  cat <<'USAGE'
Usage: restore.sh [dump-file] [--replace]

  dump-file   Path to a .dmp inside /opt/oracle/backups, or a bare file name.
              Defaults to the newest dump in that directory.
  --replace   Import into the live ORACLEDOCK_DEMO schema, replacing objects.
              Without this flag the import goes to ORACLEDOCK_DEMO_RESTORE.
USAGE
}
cleanup() {
  [ -n "$TMP_PARFILE" ] && rm -f "$TMP_PARFILE" || true
  [ -n "$TMP_SQL" ] && rm -f "$TMP_SQL" || true
}
trap cleanup EXIT

for arg in "$@"; do
  case "$arg" in
    --replace) REPLACE=1 ;;
    -h|--help) usage; exit 0 ;;
    -*) usage; exit 2 ;;
    *) [ -z "$DUMP_ARG" ] || { echo "restore: only one dump file may be given" >&2; exit 2; }
       DUMP_ARG="$arg" ;;
  esac
done

if [ "$REPLACE" -eq 1 ]; then
  TARGET_SCHEMA="$SOURCE_SCHEMA"
elif [ -z "$TARGET_SCHEMA" ]; then
  TARGET_SCHEMA="${SOURCE_SCHEMA}_RESTORE"
fi

printf '%s' "$TARGET_SCHEMA" | grep -qE '^[A-Z][A-Z0-9_]{0,29}$' \
  || die "TARGET_SCHEMA must be 1-30 characters, start with a letter, and use only A-Z, 0-9 and _"
[ -x "$SQLPLUS" ] || die "sqlplus not found at ${SQLPLUS}"
[ -x "$IMPDP" ] || die "impdp not found at ${IMPDP}"
[ -n "${ORACLE_PWD:-}" ] || die "ORACLE_PWD is not present in the container environment"
case "$ORACLE_PWD" in
  *'"'*) die "ORACLE_PWD must not contain double quotes (required by Data Pump parfiles)" ;;
  *$'\n'*) die "ORACLE_PWD must not contain newlines" ;;
esac
[ -d "$BACKUP_DIR" ] || die "backup directory ${BACKUP_DIR} does not exist"

if [ -z "$DUMP_ARG" ]; then
  DUMP_ARG="$(ls -1t "${BACKUP_DIR}"/*.dmp 2>/dev/null | head -n 1 || true)"
  [ -n "$DUMP_ARG" ] || die "no dump file found in ${BACKUP_DIR}; run backup.sh first"
fi
case "$DUMP_ARG" in
  /*) DUMP_PATH="$DUMP_ARG" ;;
  *)  DUMP_PATH="${BACKUP_DIR}/${DUMP_ARG}" ;;
esac
case "$DUMP_PATH" in
  "${BACKUP_DIR}"/*) ;;
  *) die "dump file must live under ${BACKUP_DIR}" ;;
esac
[ -f "$DUMP_PATH" ] || die "dump file not found: ${DUMP_PATH}"
DUMP_BASENAME="$(basename "$DUMP_PATH")"
LOG_NAME="restore_$(printf '%s' "$TARGET_SCHEMA" | tr '[:upper:]' '[:lower:]')_${STAMP}.log"
LOG_PATH="${BACKUP_DIR}/${LOG_NAME}"

"$SQLPLUS" -s -L / as sysdba >/dev/null <<SQL || die "could not ensure the ORACLEDOCK_BACKUP directory object"
SET DEFINE OFF
SET FEEDBACK OFF
WHENEVER SQLERROR EXIT FAILURE
ALTER SESSION SET CONTAINER = ${PDB_NAME};
CREATE OR REPLACE DIRECTORY ORACLEDOCK_BACKUP AS '${BACKUP_DIR}';
SQL

# ---------------------------------------------------------------------------
# Create or refresh the target schema with a throw-away password.
# The password is generated in memory only; nothing needs to log in as this
# schema afterwards, because verification uses SYSDBA.
# ---------------------------------------------------------------------------
RANDOM_PWD="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d '[:space:]')"
[ -n "$RANDOM_PWD" ] || die "could not generate a password for the target schema"

TMP_SQL="$(mktemp /tmp/oracledock_restore_user.XXXXXX.sql)" || die "cannot create a temporary SQL file"
chmod 600 "$TMP_SQL"
cat > "$TMP_SQL" <<SQL
SET DEFINE OFF
ALTER SESSION SET CONTAINER = ${PDB_NAME};
SET SERVEROUTPUT ON SIZE UNLIMITED
SET FEEDBACK OFF
SET VERIFY OFF
WHENEVER SQLERROR EXIT FAILURE

DECLARE
  v_users NUMBER;
  v_ts    NUMBER;
  v_ts_name VARCHAR2(30);
BEGIN
  SELECT COUNT(*) INTO v_ts FROM dba_tablespaces WHERE tablespace_name = 'ORACLEDOCK_DATA';
  IF v_ts = 1 THEN v_ts_name := 'ORACLEDOCK_DATA'; ELSE v_ts_name := 'USERS'; END IF;

  SELECT COUNT(*) INTO v_users FROM dba_users WHERE username = '${TARGET_SCHEMA}';
  IF v_users = 0 THEN
    EXECUTE IMMEDIATE 'CREATE USER ${TARGET_SCHEMA} IDENTIFIED BY "${RANDOM_PWD}" DEFAULT TABLESPACE ' || v_ts_name;
    DBMS_OUTPUT.PUT_LINE('Created restore schema ${TARGET_SCHEMA}');
  ELSE
    EXECUTE IMMEDIATE 'ALTER USER ${TARGET_SCHEMA} IDENTIFIED BY "${RANDOM_PWD}" DEFAULT TABLESPACE ' || v_ts_name;
    DBMS_OUTPUT.PUT_LINE('Reused restore schema ${TARGET_SCHEMA}');
  END IF;
  EXECUTE IMMEDIATE 'ALTER USER ${TARGET_SCHEMA} QUOTA UNLIMITED ON ' || v_ts_name;
END;
/

GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE VIEW,
      CREATE PROCEDURE, CREATE TRIGGER, CREATE TYPE, CREATE SYNONYM
  TO ${TARGET_SCHEMA};
SQL

"$SQLPLUS" -s -L / as sysdba @"$TMP_SQL" || die "could not prepare the target schema ${TARGET_SCHEMA}"
rm -f "$TMP_SQL"
TMP_SQL=""

TMP_PARFILE="$(mktemp /tmp/oracledock_impdp.XXXXXX)" || die "cannot create a temporary parfile"
chmod 600 "$TMP_PARFILE"

# Always replace objects in the target schema. On the default path that schema
# is the separate verification schema, so the live schema is still untouched.
# Using "skip" here would make repeated restores a no-op and defeat the point
# of an independent restore proof.
ACTION="replace"

{
  echo "userid=\"system/${ORACLE_PWD}@//127.0.0.1:1521/${PDB_NAME}\""
  echo "directory=ORACLEDOCK_BACKUP"
  echo "dumpfile=${DUMP_BASENAME}"
  echo "logfile=${LOG_NAME}"
  echo "schemas=${SOURCE_SCHEMA}"
  [ "$TARGET_SCHEMA" != "$SOURCE_SCHEMA" ] && echo "remap_schema=${SOURCE_SCHEMA}:${TARGET_SCHEMA}"
  echo "table_exists_action=${ACTION}"
  # The target schema is created above with a throw-away password. Without this
  # exclusion Data Pump aborts with ORA-31684 because the dump also contains
  # the SCHEMA_EXPORT/USER object.
  echo "exclude=user"
} > "$TMP_PARFILE"

echo "restore: importing ${DUMP_BASENAME} into ${TARGET_SCHEMA} (table_exists_action=${ACTION})"
set +e
"$IMPDP" parfile="$TMP_PARFILE"
impdp_rc=$?
set -e
[ "$impdp_rc" -eq 0 ] || die "Data Pump import failed with exit code ${impdp_rc}"
[ -f "$LOG_PATH" ] || die "import log ${LOG_PATH} is missing"
grep -q "successfully completed" "$LOG_PATH" || die "import log does not report success"

# ---------------------------------------------------------------------------
# Verify every table and build a persistent, machine-readable manifest.
# No credentials are printed; only row counts and table names.
# ---------------------------------------------------------------------------
COUNTS="$("$SQLPLUS" -s -L / as sysdba <<SQL
SET HEADING OFF FEEDBACK OFF PAGESIZE 0 TRIMSPOOL ON
ALTER SESSION SET CONTAINER = ${PDB_NAME};
SET SERVEROUTPUT ON SIZE UNLIMITED
WHENEVER SQLERROR EXIT FAILURE
DECLARE
  v_src_rows NUMBER := -1;
  v_dst_rows NUMBER := -1;
  v_src_tabs NUMBER := 0;
  v_dst_tabs NUMBER := 0;
  v_dst_row  NUMBER := -1;
BEGIN
  SELECT COUNT(*) INTO v_src_tabs FROM all_tables WHERE owner = '${SOURCE_SCHEMA}';
  SELECT COUNT(*) INTO v_dst_tabs FROM all_tables WHERE owner = '${TARGET_SCHEMA}';
  DBMS_OUTPUT.PUT_LINE('SRC_TABLES=' || v_src_tabs);
  DBMS_OUTPUT.PUT_LINE('DST_TABLES=' || v_dst_tabs);

  FOR t IN (SELECT table_name FROM all_tables WHERE owner = '${TARGET_SCHEMA}' ORDER BY table_name) LOOP
    v_dst_row := -1;
    BEGIN
      EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM "${TARGET_SCHEMA}"."' || t.table_name || '"' INTO v_dst_row;
    EXCEPTION WHEN OTHERS THEN v_dst_row := -1;
    END;
    DBMS_OUTPUT.PUT_LINE('TARGET_TABLE=' || t.table_name || '|' || v_dst_row);
  END LOOP;

  BEGIN
    EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM "${SOURCE_SCHEMA}"."EMPLOYEES"' INTO v_src_rows;
  EXCEPTION WHEN OTHERS THEN v_src_rows := -1;
  END;
  BEGIN
    EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM "${TARGET_SCHEMA}"."EMPLOYEES"' INTO v_dst_rows;
  EXCEPTION WHEN OTHERS THEN v_dst_rows := -1;
  END;
  DBMS_OUTPUT.PUT_LINE('SRC_ROWS=' || v_src_rows);
  DBMS_OUTPUT.PUT_LINE('DST_ROWS=' || v_dst_rows);
END;
/
SQL
)" || die "verification queries failed"

# sqlplus output is LF-only inside the container; normalise defensively with a
# bash expansion rather than `tr`, whose escape handling varies by build.
COUNTS="${COUNTS//$'\r'/}"

value_of() {
  printf '%s\n' "$COUNTS" | sed -n "s/^$1=//p" | head -n 1 || true
}
SRC_ROWS="$(value_of SRC_ROWS)"
DST_ROWS="$(value_of DST_ROWS)"
SRC_TABLES="$(value_of SRC_TABLES)"
DST_TABLES="$(value_of DST_TABLES)"

[ -n "$SRC_ROWS" ] && [ -n "$DST_ROWS" ] && [ -n "$SRC_TABLES" ] && [ -n "$DST_TABLES" ] \
  || die "could not parse verification output"

# Data Pump's import log is the authoritative record of what this dump
# contained. Comparing against the live source would be wrong: the source may
# have changed since the snapshot was taken.
LOG_TEXT="$(< "$LOG_PATH")"
LOG_TEXT="${LOG_TEXT//$'\r'/}"
DUMP_COUNTS="$(awk '
  /^\. \. imported / {
    n = split($0, q, "\"");
    if (n < 5) next;
    table = q[4];
    value = q[5];
    gsub(/^[ \t]+/, "", value);
    gsub(/[ \t]+$/, "", value);
    m = split(value, parts, /[ \t]+/);
    if (m >= 2 && parts[m] == "rows") print table "|" parts[m-1];
  }
' <<< "$LOG_TEXT")"

declare -A DUMP_ROWS=()
while IFS='|' read -r tname trows; do
  [ -n "$tname" ] || continue
  DUMP_ROWS["$tname"]="$trows"
done <<EOF
$DUMP_COUNTS
EOF

declare -A TARGET_ROWS=()
while IFS='|' read -r tname trows; do
  [ -n "$tname" ] || continue
  TARGET_ROWS["$tname"]="$trows"
done <<EOF
$(printf '%s\n' "$COUNTS" | sed -n 's/^TARGET_TABLE=//p')
EOF

PROOF_TABLES=0
TOTAL_SRC_ROWS=0
TOTAL_DST_ROWS=0
TABLE_JSON=""
MISSING=""
MISSING_JSON=""
MISMATCH=""
MISMATCH_JSON=""
while IFS= read -r tname; do
  [ -n "$tname" ] || continue
  EXPECTED="${DUMP_ROWS[$tname]}"
  TARGET_COUNT="${TARGET_ROWS[$tname]:-}"
  TOTAL_SRC_ROWS=$((TOTAL_SRC_ROWS + EXPECTED))
  SRC_JSON="$EXPECTED"
  if [ -n "$TARGET_COUNT" ]; then
    DST_JSON="$TARGET_COUNT"
    TOTAL_DST_ROWS=$((TOTAL_DST_ROWS + TARGET_COUNT))
    if [ "$TARGET_COUNT" -eq "$EXPECTED" ]; then
      MATCH=true
    else
      MATCH=false
      MISMATCH="${MISMATCH}${MISMATCH:+,}${tname}"
      MISMATCH_JSON="${MISMATCH_JSON}${MISMATCH_JSON:+,}\"${tname}\""
    fi
  else
    DST_JSON=null
    MATCH=false
    MISSING="${MISSING}${MISSING:+,}${tname}"
    MISSING_JSON="${MISSING_JSON}${MISSING_JSON:+,}\"${tname}\""
  fi
  TABLE_JSON="${TABLE_JSON}${TABLE_JSON:+,}{\"name\":\"${tname}\",\"source_rows\":${SRC_JSON},\"target_rows\":${DST_JSON},\"match\":${MATCH}}"
  if [ "$MATCH" = true ]; then PROOF_TABLES=$((PROOF_TABLES + 1)); fi
done <<EOF
$(printf '%s\n' "${!DUMP_ROWS[@]}" | sort)
EOF

EXTRA=""
EXTRA_JSON=""
for tname in $(printf '%s\n' "${!TARGET_ROWS[@]}" | sort); do
  [ -n "${DUMP_ROWS[$tname]+set}" ] && continue
  EXTRA="${EXTRA}${EXTRA:+,}${tname}"
  EXTRA_JSON="${EXTRA_JSON}${EXTRA_JSON:+,}\"${tname}\""
done

MIN_TABLES="${MIN_RESTORE_TABLES:-5}"
OK=true
REASON=""
if [ "${#DUMP_ROWS[@]}" -eq 0 ]; then
  OK=false
  REASON="could not read per-table row counts from ${LOG_NAME}"
fi
if [ "$DST_TABLES" -lt "$MIN_TABLES" ]; then
  OK=false
  REASON="${REASON:+$REASON; }restored schema ${TARGET_SCHEMA} has only ${DST_TABLES} tables (minimum ${MIN_TABLES})"
fi
if [ "${#DUMP_ROWS[@]}" -gt 0 ] && [ -n "$MISSING" ]; then
  OK=false
  REASON="${REASON:+$REASON; }missing tables in ${TARGET_SCHEMA}: ${MISSING}"
fi
if [ "${#DUMP_ROWS[@]}" -gt 0 ] && [ -n "$MISMATCH" ]; then
  OK=false
  REASON="${REASON:+$REASON; }row count mismatch: ${MISMATCH}"
fi

if [ -n "$REASON" ]; then REASON_JSON="\"${REASON}\""; else REASON_JSON=null; fi
if [ "$REPLACE" -eq 1 ]; then REPLACE_JSON=true; else REPLACE_JSON=false; fi
if [ "${#DUMP_ROWS[@]}" -gt 0 ] && [ -z "$MISSING" ] && [ -z "$MISMATCH" ]; then
  ROWS_MATCHED=true
else
  ROWS_MATCHED=false
fi
VERIFIED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
MANIFEST_PATH="${LOG_PATH%.log}.manifest.json"

cat > "$MANIFEST_PATH" <<JSON
{
  "format": "oracledock-restore-manifest/1",
  "ok": ${OK},
  "source": "${SOURCE_SCHEMA}",
  "target": "${TARGET_SCHEMA}",
  "dump": "${DUMP_BASENAME}",
  "replace": ${REPLACE_JSON},
  "verified_at": "${VERIFIED_AT}",
  "source_tables": ${#DUMP_ROWS[@]},
  "target_tables": ${DST_TABLES},
  "verified_tables": ${PROOF_TABLES},
  "source_rows": ${TOTAL_SRC_ROWS},
  "target_rows": ${TOTAL_DST_ROWS},
  "rows_matched": ${ROWS_MATCHED},
  "missing_tables": [${MISSING_JSON}],
  "extra_tables": [${EXTRA_JSON}],
  "row_mismatches": [${MISMATCH_JSON}],
  "tables": [${TABLE_JSON}],
  "log": "${LOG_NAME}",
  "error": ${REASON_JSON}
}
JSON

PROOF_LINE="$(< "$MANIFEST_PATH")"
PROOF_LINE="${PROOF_LINE//$'\r'/}"
PROOF_LINE="${PROOF_LINE//$'\n'/}"
echo "RESTORE_PROOF ${PROOF_LINE}"

if [ "$OK" != true ]; then
  die "restore verification failed: ${REASON:-unknown reason} (manifest ${MANIFEST_PATH})"
fi

echo "RESTORE_OK target=${TARGET_SCHEMA} src_rows=${SRC_ROWS} dst_rows=${DST_ROWS} src_tables=${SRC_TABLES} dst_tables=${DST_TABLES} log=${LOG_PATH} manifest=${MANIFEST_PATH}"
exit 0
