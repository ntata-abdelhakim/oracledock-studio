-- OracleDock Studio - 01: tablespace and schema storage settings.
-- Runs as SYSDBA inside the container; targets FREEPDB1 explicitly.
-- Idempotent: safe to re-run on an existing database.
SET DEFINE OFF
ALTER SESSION SET CONTAINER = FREEPDB1;
SET SERVEROUTPUT ON SIZE UNLIMITED
SET FEEDBACK OFF
SET VERIFY OFF
SET ECHO OFF
WHENEVER SQLERROR EXIT FAILURE

DECLARE
  v_count NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_count
    FROM dba_tablespaces
   WHERE tablespace_name = 'ORACLEDOCK_DATA';

  IF v_count = 0 THEN
    EXECUTE IMMEDIATE q'[
      CREATE SMALLFILE TABLESPACE ORACLEDOCK_DATA
        DATAFILE '/opt/oracle/oradata/FREE/FREEPDB1/oracledock_data01.dbf'
        SIZE 64M AUTOEXTEND ON NEXT 16M MAXSIZE 2G
    ]';
    DBMS_OUTPUT.PUT_LINE('Created tablespace ORACLEDOCK_DATA');
  ELSE
    DBMS_OUTPUT.PUT_LINE('Tablespace ORACLEDOCK_DATA already exists');
  END IF;

  EXECUTE IMMEDIATE
    'ALTER USER ORACLEDOCK_DEMO DEFAULT TABLESPACE ORACLEDOCK_DATA '
    || 'QUOTA UNLIMITED ON ORACLEDOCK_DATA';
  DBMS_OUTPUT.PUT_LINE('ORACLEDOCK_DEMO default tablespace is ORACLEDOCK_DATA with unlimited quota');
END;
/
