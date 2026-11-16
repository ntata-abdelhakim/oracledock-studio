#!/usr/bin/env bash
# OracleDock Studio - logical backup of the demonstration schema.
#
# Runs INSIDE the Oracle container:
#   docker compose exec -T oracle-free bash /opt/oracle/scripts/db/backup.sh
#
# Properties:
#   - Data Pump schema export with flashback consistency
#   - dump file written directly to the ./backups bind mount
#   - password supplied through a 0600 parfile (never argv, never logged)
#   - SHA-256 checksum recorded next to the dump
#
# Exit codes: 0 success, 1 failure.
set -euo pipefail

ORACLE_SID="${ORACLE_SID:-FREE}"
ORACLE_HOME="${ORACLE_HOME:-/opt/oracle/product/26ai/dbhomeFree}"
PDB_NAME="${ORACLE_PDB:-FREEPDB1}"
BACKUP_DIR="${BACKUP_DIR:-/opt/oracle/backups}"
SCHEMA="${SCHEMA:-ORACLEDOCK_DEMO}"
export ORACLE_SID ORACLE_HOME

SQLPLUS="${ORACLE_HOME}/bin/sqlplus"
EXPDP="${ORACLE_HOME}/bin/expdp"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP_NAME="$(printf '%s' "$SCHEMA" | tr '[:upper:]' '[:lower:]')_${STAMP}.dmp"
LOG_NAME="$(printf '%s' "$SCHEMA" | tr '[:upper:]' '[:lower:]')_${STAMP}.log"
DUMP_PATH="${BACKUP_DIR}/${DUMP_NAME}"
LOG_PATH="${BACKUP_DIR}/${LOG_NAME}"
TMP_PARFILE=""

die() { echo "backup: $*" >&2; exit 1; }
cleanup() { [ -n "$TMP_PARFILE" ] && rm -f "$TMP_PARFILE" || true; }
trap cleanup EXIT

[ -x "$SQLPLUS" ] || die "sqlplus not found at ${SQLPLUS}"
[ -x "$EXPDP" ] || die "expdp not found at ${EXPDP}"
[ -n "${ORACLE_PWD:-}" ] || die "ORACLE_PWD is not present in the container environment"
case "$ORACLE_PWD" in
  *'"'*) die "ORACLE_PWD must not contain double quotes (required by Data Pump parfiles)" ;;
  *$'\n'*) die "ORACLE_PWD must not contain newlines" ;;
esac

[ -d "$BACKUP_DIR" ] || die "backup directory ${BACKUP_DIR} does not exist (is ./backups mounted?)"
if ! touch "${BACKUP_DIR}/.write-test.$$" 2>/dev/null; then
  die "backup directory ${BACKUP_DIR} is not writable by the oracle user"
fi
rm -f "${BACKUP_DIR}/.write-test.$$"

"$SQLPLUS" -s -L / as sysdba >/dev/null <<SQL || die "could not ensure the ORACLEDOCK_BACKUP directory object"
SET DEFINE OFF
SET FEEDBACK OFF
WHENEVER SQLERROR EXIT FAILURE
ALTER SESSION SET CONTAINER = ${PDB_NAME};
CREATE OR REPLACE DIRECTORY ORACLEDOCK_BACKUP AS '${BACKUP_DIR}';
SQL

TMP_PARFILE="$(mktemp /tmp/oracledock_expdp.XXXXXX)" || die "cannot create a temporary parfile"
chmod 600 "$TMP_PARFILE"

cat > "$TMP_PARFILE" <<PAR
userid="system/${ORACLE_PWD}@//127.0.0.1:1521/${PDB_NAME}"
directory=ORACLEDOCK_BACKUP
schemas=${SCHEMA}
dumpfile=${DUMP_NAME}
logfile=${LOG_NAME}
flashback_time=systimestamp
PAR

echo "backup: exporting schema ${SCHEMA} to ${DUMP_PATH}"
set +e
"$EXPDP" parfile="$TMP_PARFILE"
expdp_rc=$?
set -e
[ "$expdp_rc" -eq 0 ] || die "Data Pump export failed with exit code ${expdp_rc}"

[ -s "$DUMP_PATH" ] || die "dump file ${DUMP_PATH} was not created or is empty"
[ -f "$LOG_PATH" ] || die "Data Pump log ${LOG_PATH} is missing"
grep -q "successfully completed" "$LOG_PATH" || die "Data Pump log does not report success"

CHECKSUM_PATH="${DUMP_PATH}.sha256"
if command -v sha256sum >/dev/null 2>&1; then
  ( cd "$BACKUP_DIR" && sha256sum "$DUMP_NAME" > "${DUMP_NAME}.sha256" )
  echo "backup: checksum $(cat "$CHECKSUM_PATH")"
else
  echo "backup: sha256sum unavailable; no checksum written" >&2
fi

SIZE_BYTES="$(wc -c < "$DUMP_PATH" | tr -d ' ')"
echo "BACKUP_OK dump=${DUMP_PATH} bytes=${SIZE_BYTES} log=${LOG_PATH}"
exit 0
