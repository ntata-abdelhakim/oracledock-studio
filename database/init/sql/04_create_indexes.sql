-- OracleDock Studio - 04: indexes supporting the demonstration queries.
-- Guarded against ORA-00955 so the module is idempotent.
SET DEFINE OFF
ALTER SESSION SET CONTAINER = FREEPDB1;
SET SERVEROUTPUT ON SIZE UNLIMITED
SET FEEDBACK OFF
SET VERIFY OFF
SET ECHO OFF
WHENEVER SQLERROR EXIT FAILURE

DECLARE
  PROCEDURE create_index(p_ddl VARCHAR2, p_name VARCHAR2) IS
  BEGIN
    EXECUTE IMMEDIATE p_ddl;
    DBMS_OUTPUT.PUT_LINE('Created index ' || p_name);
  EXCEPTION
    WHEN OTHERS THEN
      IF SQLCODE = -955 THEN
        DBMS_OUTPUT.PUT_LINE('Index ' || p_name || ' already exists');
      ELSE
        RAISE;
      END IF;
  END;
BEGIN
  create_index('CREATE INDEX oracledock_demo.ix_employees_department ON oracledock_demo.employees (department_id)',
               'IX_EMPLOYEES_DEPARTMENT');
  create_index('CREATE INDEX oracledock_demo.ix_employees_manager ON oracledock_demo.employees (manager_id)',
               'IX_EMPLOYEES_MANAGER');
  create_index('CREATE INDEX oracledock_demo.ix_employees_name ON oracledock_demo.employees (last_name, first_name)',
               'IX_EMPLOYEES_NAME');
  create_index('CREATE INDEX oracledock_demo.ix_projects_department ON oracledock_demo.projects (department_id)',
               'IX_PROJECTS_DEPARTMENT');
  create_index('CREATE INDEX oracledock_demo.ix_projects_status ON oracledock_demo.projects (status)',
               'IX_PROJECTS_STATUS');
  create_index('CREATE INDEX oracledock_demo.ix_ep_project ON oracledock_demo.employee_projects (project_id)',
               'IX_EP_PROJECT');
END;
/
