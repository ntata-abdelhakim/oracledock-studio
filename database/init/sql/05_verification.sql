-- OracleDock Studio - 05: post-initialization verification.
-- This is the module whose failure aborts the image bootstrap, so every
-- assertion below must be deterministic. Because SQL*Plus connects as SYS,
-- catalog lookups use ALL_/DBA_ views with explicit owner predicates.
SET DEFINE OFF
ALTER SESSION SET CONTAINER = FREEPDB1;
SET SERVEROUTPUT ON SIZE UNLIMITED
SET FEEDBACK OFF
SET VERIFY OFF
SET ECHO OFF
SET PAGESIZE 200
SET LINESIZE 200
WHENEVER SQLERROR EXIT FAILURE

DECLARE
  v_count NUMBER;

  PROCEDURE assert_true(p_condition BOOLEAN, p_message VARCHAR2) IS
  BEGIN
    IF p_condition IS NULL OR NOT p_condition THEN
      RAISE_APPLICATION_ERROR(-20010, 'Verification failed: ' || p_message);
    END IF;
  END;

  PROCEDURE assert_min_rows(p_table VARCHAR2, p_min NUMBER) IS
    v_rows NUMBER;
  BEGIN
    EXECUTE IMMEDIATE 'SELECT COUNT(*) FROM oracledock_demo.' || p_table INTO v_rows;
    IF v_rows < p_min THEN
      RAISE_APPLICATION_ERROR(-20011,
        'Verification failed: ' || p_table || ' has ' || v_rows || ' rows, expected at least ' || p_min);
    END IF;
    DBMS_OUTPUT.PUT_LINE(RPAD(p_table, 20) || ' rows: ' || v_rows);
  END;
BEGIN
  -- Storage
  SELECT COUNT(*) INTO v_count FROM dba_tablespaces WHERE tablespace_name = 'ORACLEDOCK_DATA';
  assert_true(v_count = 1, 'tablespace ORACLEDOCK_DATA is missing');

  SELECT COUNT(*) INTO v_count
    FROM dba_users
   WHERE username = 'ORACLEDOCK_DEMO' AND default_tablespace = 'ORACLEDOCK_DATA';
  assert_true(v_count = 1, 'ORACLEDOCK_DEMO does not default to ORACLEDOCK_DATA');

  SELECT COUNT(*) INTO v_count
    FROM dba_ts_quotas
   WHERE username = 'ORACLEDOCK_DEMO' AND tablespace_name = 'ORACLEDOCK_DATA';
  assert_true(v_count >= 1, 'ORACLEDOCK_DEMO has no quota on ORACLEDOCK_DATA');

  -- Relational objects
  SELECT COUNT(*) INTO v_count
    FROM all_tables
   WHERE owner = 'ORACLEDOCK_DEMO'
     AND table_name IN ('DEPARTMENTS', 'EMPLOYEES', 'PROJECTS', 'EMPLOYEE_PROJECTS', 'PERSISTENCE_LOG');
  assert_true(v_count = 5, 'expected 5 demonstration tables, found ' || v_count);
  DBMS_OUTPUT.PUT_LINE('tables: ' || v_count || '/5');

  SELECT COUNT(*) INTO v_count
    FROM all_constraints
   WHERE owner = 'ORACLEDOCK_DEMO' AND constraint_type = 'P' AND status = 'ENABLED';
  assert_true(v_count >= 5, 'expected at least 5 enabled primary keys, found ' || v_count);
  DBMS_OUTPUT.PUT_LINE('primary keys: ' || v_count);

  SELECT COUNT(*) INTO v_count
    FROM all_constraints
   WHERE owner = 'ORACLEDOCK_DEMO' AND constraint_type = 'R' AND status = 'ENABLED';
  assert_true(v_count >= 5, 'expected at least 5 enabled foreign keys, found ' || v_count);
  DBMS_OUTPUT.PUT_LINE('foreign keys: ' || v_count);

  SELECT COUNT(*) INTO v_count
    FROM all_indexes
   WHERE owner = 'ORACLEDOCK_DEMO' AND index_name LIKE 'IX\_%' ESCAPE '\';
  assert_true(v_count >= 5, 'expected at least 5 application indexes, found ' || v_count);
  DBMS_OUTPUT.PUT_LINE('application indexes: ' || v_count);

  -- Data
  assert_min_rows('DEPARTMENTS', 5);
  assert_min_rows('EMPLOYEES', 12);
  assert_min_rows('PROJECTS', 6);
  assert_min_rows('EMPLOYEE_PROJECTS', 12);

  SELECT COUNT(*) INTO v_count
    FROM oracledock_demo.employees e
    JOIN oracledock_demo.departments d ON d.department_id = e.department_id;
  assert_true(v_count >= 12, 'employee/department join returned ' || v_count || ' rows');

  SELECT COUNT(*) INTO v_count
    FROM oracledock_demo.departments
   WHERE department_name = 'Research & Development';
  assert_true(v_count = 1, 'ampersand literal was not preserved in DEPARTMENTS');

  DBMS_OUTPUT.PUT_LINE('VERIFICATION PASSED');
END;
/

PROMPT
PROMPT Headcount by department
SELECT d.department_name, COUNT(e.employee_id) AS headcount
  FROM oracledock_demo.departments d
  LEFT JOIN oracledock_demo.employees e ON e.department_id = d.department_id
 GROUP BY d.department_name
 ORDER BY d.department_name;

PROMPT
PROMPT Projects with their owning department
SELECT p.project_name, d.department_name, p.status, p.budget
  FROM oracledock_demo.projects p
  JOIN oracledock_demo.departments d ON d.department_id = p.department_id
 ORDER BY p.project_name;

PROMPT
PROMPT Assignment matrix
SELECT e.last_name, p.project_name, ep.role, ep.allocated_pct
  FROM oracledock_demo.employee_projects ep
  JOIN oracledock_demo.employees e ON e.employee_id = ep.employee_id
  JOIN oracledock_demo.projects  p ON p.project_id  = ep.project_id
 ORDER BY e.last_name, p.project_name;
