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
RANDOM_PWD="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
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

if [ "$REPLACE" -eq 1 ]; then
  ACTION="replace"
else
  ACTION="skip"
fi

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
# Verify row and table counts (never prints credentials).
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
BEGIN
  SELECT COUNT(*) INTO v_src_tabs FROM all_tables WHERE owner = '${SOURCE_SCHEMA}';
  SELECT COUNT(*) INTO v_dst_tabs FROM all_tables WHERE owner = '${TARGET_SCHEMA}';
  IF v_src_tabs > 0 THEN
    EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM ${SOURCE_SCHEMA}.employees' INTO v_src_rows;
  END IF;
  IF v_dst_tabs > 0 THEN
    EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM ${TARGET_SCHEMA}.employees' INTO v_dst_rows;
  END IF;
  DBMS_OUTPUT.PUT_LINE('SRC_ROWS=' || v_src_rows);
  DBMS_OUTPUT.PUT_LINE('DST_ROWS=' || v_dst_rows);
  DBMS_OUTPUT.PUT_LINE('SRC_TABLES=' || v_src_tabs);
  DBMS_OUTPUT.PUT_LINE('DST_TABLES=' || v_dst_tabs);
END;
/
SQL
)" || die "verification queries failed"

value_of() {
  printf '%s\n' "$COUNTS" | tr -d '\r' | sed -n "s/^$1=//p" | head -n 1 || true
}
SRC_ROWS="$(value_of SRC_ROWS)"
DST_ROWS="$(value_of DST_ROWS)"
SRC_TABLES="$(value_of SRC_TABLES)"
DST_TABLES="$(value_of DST_TABLES)"

[ -n "$SRC_ROWS" ] && [ -n "$DST_ROWS" ] && [ -n "$SRC_TABLES" ] && [ -n "$DST_TABLES" ] \
  || die "could not parse verification output"

[ "$DST_TABLES" -ge 5 ] || die "restored schema ${TARGET_SCHEMA} has only ${DST_TABLES} tables"
if [ "$SRC_ROWS" -ge 0 ] && [ "$DST_ROWS" -ne "$SRC_ROWS" ]; then
  die "row count mismatch: ${SOURCE_SCHEMA}=${SRC_ROWS}, ${TARGET_SCHEMA}=${DST_ROWS}"
fi
if [ "$REPLACE" -eq 0 ] && [ "$SRC_ROWS" -lt 0 ]; then
  echo "restore: source schema ${SOURCE_SCHEMA} is absent; structural verification only" >&2
fi

echo "RESTORE_OK target=${TARGET_SCHEMA} src_rows=${SRC_ROWS} dst_rows=${DST_ROWS} src_tables=${SRC_TABLES} dst_tables=${DST_TABLES} log=${LOG_PATH}"
exit 0
