#!/usr/bin/env bash
# OracleDock Studio - schema bootstrap.
#
# IMPORTANT: the Oracle image's runUserScripts.sh *sources* this file
# (`. "$f"`), it does not execute it. Consequences:
#   - no shebang and no executable bit are required;
#   - shell options set here would leak into the image's startup shell,
#     so this script deliberately does NOT call `set -e` and checks every
#     command explicitly;
#   - `exit 1` aborts the container entrypoint on purpose (hard failure).
#
# This image ships a prebuilt database, so the image never runs the
# "setup" hook; the "startup" hook runs on every container start instead.
# The script is idempotent: it always synchronises the demo user, then
# applies the SQL modules only when the schema is not yet initialized.
# Re-apply explicitly with FORCE_INIT=1 (scripts/init.ps1 does that).
#
# Mounted at /opt/oracle/scripts/startup/00_bootstrap.sh.

ORACLE_SID="${ORACLE_SID:-FREE}"
ORACLE_HOME="${ORACLE_HOME:-/opt/oracle/product/26ai/dbhomeFree}"
export ORACLE_SID ORACLE_HOME

SQLPLUS="${ORACLE_HOME}/bin/sqlplus"
SQL_DIR="${SQL_DIR:-/opt/oracle/initdb}"
DEMO_USER="${DEMO_SCHEMA:-ORACLEDOCK_DEMO}"
PDB_NAME="${ORACLE_PDB:-FREEPDB1}"
FORCE_INIT="${FORCE_INIT:-0}"
TMP_SQL=""

log()  { printf '[oracledock-init] %s\n' "$*"; }
fail() {
  printf '[oracledock-init] ERROR: %s\n' "$*" >&2
  if [ -n "$TMP_SQL" ] && [ -f "$TMP_SQL" ]; then rm -f "$TMP_SQL"; fi
  exit 1
}

schema_initialized() {
  "$SQLPLUS" -s -L / as sysdba 2>/dev/null <<SQL | grep -q 'INITIALIZED'
SET HEADING OFF FEEDBACK OFF PAGESIZE 0
ALTER SESSION SET CONTAINER = ${PDB_NAME};
SELECT 'INITIALIZED' FROM all_tables
 WHERE owner = '${DEMO_USER}' AND table_name = 'PERSISTENCE_LOG';
EXIT
SQL
}

# ---------------------------------------------------------------------------
# Preconditions
# ---------------------------------------------------------------------------
[ -x "$SQLPLUS" ] || fail "sqlplus not found or not executable at $SQLPLUS"
[ -f "$SQL_DIR/01_create_schema.sql" ] || fail "SQL scripts not mounted at $SQL_DIR"
[ -n "${DEMO_SCHEMA_PASSWORD:-}" ] || fail "DEMO_SCHEMA_PASSWORD is not set in the container environment"

printf '%s' "$DEMO_USER" | grep -qE '^[A-Z][A-Z0-9_]{0,29}$' \
  || fail "DEMO_SCHEMA must be 1-30 characters, start with a letter, and use only A-Z, 0-9 and _"
printf '%s' "$PDB_NAME" | grep -qE '^[A-Z][A-Z0-9_]{0,29}$' \
  || fail "ORACLE_PDB must be a valid pluggable database identifier"

if [ "${#DEMO_SCHEMA_PASSWORD}" -lt 12 ] || [ "${#DEMO_SCHEMA_PASSWORD}" -gt 30 ]; then
  fail "DEMO_SCHEMA_PASSWORD must be 12-30 characters long"
fi
if printf '%s' "$DEMO_SCHEMA_PASSWORD" | grep -qE '[^A-Za-z0-9._#$@!%^*?+-]'; then
  fail "DEMO_SCHEMA_PASSWORD contains a character outside A-Z a-z 0-9 . _ # \$ @ ! % ^ * ? + -"
fi
if ! printf '%s' "$DEMO_SCHEMA_PASSWORD" | grep -qE '[A-Z]' \
   || ! printf '%s' "$DEMO_SCHEMA_PASSWORD" | grep -qE '[a-z]' \
   || ! printf '%s' "$DEMO_SCHEMA_PASSWORD" | grep -qE '[0-9]'; then
  fail "DEMO_SCHEMA_PASSWORD must contain at least one uppercase letter, one lowercase letter and one digit"
fi

# Optional monitoring user. When MONITOR_SCHEMA_PASSWORD is set, a dedicated
# least-privilege ORACLEDOCK_MONITOR account is provisioned for the
# observability center. It receives SELECT on specific dynamic performance
# and data dictionary views only - never DBA, never SYSDBA, never write
# privileges on application objects.
MONITOR_USER="${MONITOR_SCHEMA:-ORACLEDOCK_MONITOR}"
MONITOR_PASSWORD="${MONITOR_SCHEMA_PASSWORD:-}"
if [ -n "$MONITOR_PASSWORD" ]; then
  printf '%s' "$MONITOR_USER" | grep -qE '^[A-Z][A-Z0-9_]{0,29}$' \
    || fail "MONITOR_SCHEMA must be 1-30 characters, start with a letter, and use only A-Z, 0-9 and _"
  if [ "${#MONITOR_PASSWORD}" -lt 12 ] || [ "${#MONITOR_PASSWORD}" -gt 30 ]; then
    fail "MONITOR_SCHEMA_PASSWORD must be 12-30 characters long"
  fi
  if printf '%s' "$MONITOR_PASSWORD" | grep -qE '[^A-Za-z0-9._#$@!%^*?+-]'; then
    fail "MONITOR_SCHEMA_PASSWORD contains a character outside A-Z a-z 0-9 . _ # \$ @ ! % ^ * ? + -"
  fi
  if ! printf '%s' "$MONITOR_PASSWORD" | grep -qE '[A-Z]' \
     || ! printf '%s' "$MONITOR_PASSWORD" | grep -qE '[a-z]' \
     || ! printf '%s' "$MONITOR_PASSWORD" | grep -qE '[0-9]'; then
    fail "MONITOR_SCHEMA_PASSWORD must contain at least one uppercase letter, one lowercase letter and one digit"
  fi
fi

# ---------------------------------------------------------------------------
# Wait for the instance to accept SYSDBA connections
# ---------------------------------------------------------------------------
log "Waiting for instance ${ORACLE_SID} to accept SYSDBA connections..."
attempt=1
max_attempts=60
ready=0
while [ "$attempt" -le "$max_attempts" ]; do
  if "$SQLPLUS" -s -L / as sysdba >/dev/null 2>&1 <<'SQL'
SET HEADING OFF FEEDBACK OFF PAGESIZE 0
WHENEVER SQLERROR EXIT FAILURE
SELECT 1 FROM dual;
EXIT
SQL
  then
    ready=1
    break
  fi
  sleep 5
  attempt=$((attempt + 1))
done
[ "$ready" -eq 1 ] || fail "database did not become available within 5 minutes"
log "Instance ${ORACLE_SID} is accepting connections (attempt ${attempt})"

# ---------------------------------------------------------------------------
# Wait for the pluggable database to be open before switching containers
# ---------------------------------------------------------------------------
log "Waiting for pluggable database ${PDB_NAME} to open..."
attempt=1
pdb_ready=0
while [ "$attempt" -le "$max_attempts" ]; do
  if "$SQLPLUS" -s -L / as sysdba 2>/dev/null <<SQL | grep -qx 'PDB=READ WRITE'
SET HEADING OFF FEEDBACK OFF PAGESIZE 0
WHENEVER SQLERROR EXIT FAILURE
SELECT 'PDB=' || open_mode FROM v\$pdbs WHERE name = '${PDB_NAME}';
EXIT
SQL
  then
    pdb_ready=1
    break
  fi
  sleep 5
  attempt=$((attempt + 1))
done
[ "$pdb_ready" -eq 1 ] || fail "pluggable database ${PDB_NAME} did not open within 5 minutes"
log "Pluggable database ${PDB_NAME} is READ WRITE (attempt ${attempt})"

# ---------------------------------------------------------------------------
# Provision the demonstration schema in the pluggable database
# ---------------------------------------------------------------------------
umask 077
TMP_SQL="$(mktemp /tmp/oracledock_user.XXXXXX.sql)" || fail "cannot create a temporary SQL file"
trap 'rm -f "$TMP_SQL"' RETURN 2>/dev/null || true

cat > "$TMP_SQL" <<SQL || fail "cannot write $TMP_SQL"
SET DEFINE OFF
ALTER SESSION SET CONTAINER = ${PDB_NAME};
SET SERVEROUTPUT ON SIZE UNLIMITED
SET FEEDBACK OFF
SET VERIFY OFF
SET ECHO OFF
WHENEVER SQLERROR EXIT FAILURE

DECLARE
  v_users NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_users FROM dba_users WHERE username = '${DEMO_USER}';
  IF v_users = 0 THEN
    EXECUTE IMMEDIATE 'CREATE USER ${DEMO_USER} IDENTIFIED BY "${DEMO_SCHEMA_PASSWORD}" DEFAULT TABLESPACE USERS';
    DBMS_OUTPUT.PUT_LINE('Created schema user ${DEMO_USER}');
  ELSE
    EXECUTE IMMEDIATE 'ALTER USER ${DEMO_USER} IDENTIFIED BY "${DEMO_SCHEMA_PASSWORD}"';
    DBMS_OUTPUT.PUT_LINE('Schema user ${DEMO_USER} already existed; password synchronised');
  END IF;
END;
/

GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE VIEW,
      CREATE PROCEDURE, CREATE TRIGGER, CREATE TYPE, CREATE SYNONYM
  TO ${DEMO_USER};
SQL

log "Provisioning schema user ${DEMO_USER} in ${PDB_NAME}..."
"$SQLPLUS" -s -L / as sysdba @"$TMP_SQL" || fail "schema user provisioning failed"
rm -f "$TMP_SQL"
TMP_SQL=""

# ---------------------------------------------------------------------------
# Provision the dedicated monitoring user (opt-in via MONITOR_SCHEMA_PASSWORD)
# ---------------------------------------------------------------------------
if [ -n "$MONITOR_PASSWORD" ]; then
  umask 077
  TMP_SQL="$(mktemp /tmp/oracledock_monitor.XXXXXX.sql)" || fail "cannot create a temporary SQL file"
  trap 'rm -f "$TMP_SQL"' RETURN 2>/dev/null || true

  cat > "$TMP_SQL" <<SQL || fail "cannot write $TMP_SQL"
SET DEFINE OFF
ALTER SESSION SET CONTAINER = ${PDB_NAME};
SET SERVEROUTPUT ON SIZE UNLIMITED
SET FEEDBACK OFF
SET VERIFY OFF
SET ECHO OFF
WHENEVER SQLERROR EXIT FAILURE

DECLARE
  v_users NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_users FROM dba_users WHERE username = '${MONITOR_USER}';
  IF v_users = 0 THEN
    EXECUTE IMMEDIATE 'CREATE USER ${MONITOR_USER} IDENTIFIED BY "${MONITOR_PASSWORD}"';
    DBMS_OUTPUT.PUT_LINE('Created monitoring user ${MONITOR_USER}');
  ELSE
    EXECUTE IMMEDIATE 'ALTER USER ${MONITOR_USER} IDENTIFIED BY "${MONITOR_PASSWORD}"';
    DBMS_OUTPUT.PUT_LINE('Monitoring user ${MONITOR_USER} already existed; password synchronised');
  END IF;
END;
/

GRANT CREATE SESSION TO ${MONITOR_USER};

-- Dynamic performance views used by the observability collector.
-- Grant on the underlying fixed V_$ views: Oracle rejects GRANT on the
-- V$ synonyms with ORA-02030 ("can only select from fixed tables/views").
GRANT SELECT ON v_\$instance       TO ${MONITOR_USER};
GRANT SELECT ON v_\$database       TO ${MONITOR_USER};
GRANT SELECT ON v_\$parameter      TO ${MONITOR_USER};
GRANT SELECT ON v_\$session        TO ${MONITOR_USER};
GRANT SELECT ON v_\$sys_time_model TO ${MONITOR_USER};
GRANT SELECT ON v_\$resource_limit TO ${MONITOR_USER};
GRANT SELECT ON v_\$sgainfo        TO ${MONITOR_USER};
GRANT SELECT ON v_\$pgastat        TO ${MONITOR_USER};
GRANT SELECT ON v_\$sql            TO ${MONITOR_USER};

-- Data dictionary views for tablespace and object monitoring.
GRANT SELECT ON dba_tablespaces      TO ${MONITOR_USER};
GRANT SELECT ON dba_data_files       TO ${MONITOR_USER};
GRANT SELECT ON dba_free_space       TO ${MONITOR_USER};
GRANT SELECT ON dba_temp_files       TO ${MONITOR_USER};
GRANT SELECT ON dba_temp_free_space  TO ${MONITOR_USER};
GRANT SELECT ON dba_objects          TO ${MONITOR_USER};
SQL

  log "Provisioning monitoring user ${MONITOR_USER} in ${PDB_NAME}..."
  "$SQLPLUS" -s -L / as sysdba @"$TMP_SQL" || fail "monitoring user provisioning failed"
  rm -f "$TMP_SQL"
  TMP_SQL=""
else
  log "MONITOR_SCHEMA_PASSWORD not set; observability center will report Oracle metrics as UNAVAILABLE"
fi

# ---------------------------------------------------------------------------
# Apply the ordered SQL modules (01..05), unless already initialized
# ---------------------------------------------------------------------------
if [ "$FORCE_INIT" != "1" ] && schema_initialized; then
  log "Schema ${DEMO_USER} is already initialized; skipping SQL modules (FORCE_INIT=1 re-applies them)"
else
  for f in "$SQL_DIR"/0[1-9]_*.sql; do
    [ -f "$f" ] || fail "expected SQL module not found: $f"
    log "Applying $(basename "$f")"
    "$SQLPLUS" -s -L / as sysdba @"$f" || fail "SQL module $(basename "$f") failed"
  done
  log "Initialization finished successfully (schema ${DEMO_USER}, pdb ${PDB_NAME})"
fi
