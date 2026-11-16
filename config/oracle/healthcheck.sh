#!/usr/bin/env bash
# OracleDock Studio - container-side readiness probe.
#
# Exit codes:
#   0  CDB and FREEPDB1 are READ WRITE, the SQL probe succeeds, and the
#      listener advertises the pluggable database service
#   1  any of the above is not true yet
#
# Invoked by the compose healthcheck every 30 s. It deliberately uses OS
# authentication (`/ as sysdba`) so no password ever appears on a command line.
set -u

ORACLE_SID="${ORACLE_SID:-FREE}"
ORACLE_HOME="${ORACLE_HOME:-/opt/oracle/product/26ai/dbhomeFree}"
PDB_NAME="${ORACLE_PDB:-FREEPDB1}"
export ORACLE_SID ORACLE_HOME

SQLPLUS="${ORACLE_HOME}/bin/sqlplus"
LSNRCTL="${ORACLE_HOME}/bin/lsnrctl"

[ -x "$SQLPLUS" ] || { echo "healthcheck: sqlplus not found at ${SQLPLUS}"; exit 1; }

sql_out="$("$SQLPLUS" -s -L / as sysdba 2>&1 <<SQL
SET HEADING OFF FEEDBACK OFF PAGESIZE 0 TRIMSPOOL ON LINESIZE 200
WHENEVER SQLERROR EXIT FAILURE
SELECT 'CDB=' || open_mode FROM v\$database;
SELECT 'PDB=' || open_mode FROM v\$pdbs WHERE name = '${PDB_NAME}';
SELECT 'PROBE=OK' FROM dual;
EXIT
SQL
)" || { echo "healthcheck: sqlplus probe failed: ${sql_out}"; exit 1; }

clean="$(printf '%s\n' "$sql_out" | tr -d '\r' | sed '/^[[:space:]]*$/d')"

if ! printf '%s\n' "$clean" | grep -qx 'CDB=READ WRITE'; then
  echo "healthcheck: CDB is not READ WRITE"
  printf '%s\n' "$clean"
  exit 1
fi

if ! printf '%s\n' "$clean" | grep -qx 'PDB=READ WRITE'; then
  echo "healthcheck: ${PDB_NAME} is not READ WRITE"
  printf '%s\n' "$clean"
  exit 1
fi

if ! printf '%s\n' "$clean" | grep -qx 'PROBE=OK'; then
  echo "healthcheck: SQL probe did not return PROBE=OK"
  printf '%s\n' "$clean"
  exit 1
fi

if [ -x "$LSNRCTL" ]; then
  if ! lsnr_out="$("$LSNRCTL" status 2>&1)"; then
    echo "healthcheck: listener is not running"
    exit 1
  fi
  if ! printf '%s\n' "$lsnr_out" | grep -qi "Service \"${PDB_NAME}\" has"; then
    echo "healthcheck: listener has not registered service ${PDB_NAME} yet"
    exit 1
  fi
fi

echo "healthy: CDB and ${PDB_NAME} are READ WRITE, listener service registered"
exit 0
