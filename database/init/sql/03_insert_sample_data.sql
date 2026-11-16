-- OracleDock Studio - 03: idempotent sample data.
-- MERGE statements keyed on natural/primary keys make this module safe to
-- re-run without duplicating rows. SET DEFINE OFF keeps the literal '&'
-- in 'Research & Development' intact.
SET DEFINE OFF
ALTER SESSION SET CONTAINER = FREEPDB1;
SET SERVEROUTPUT ON SIZE UNLIMITED
SET FEEDBACK OFF
SET VERIFY OFF
SET ECHO OFF
WHENEVER SQLERROR EXIT FAILURE

MERGE INTO oracledock_demo.departments t
USING (
  SELECT 10 department_id, 'Engineering' department_name, 'London' location FROM dual
  UNION ALL SELECT 20, 'Finance', 'Paris' FROM dual
  UNION ALL SELECT 30, 'Research & Development', 'Berlin' FROM dual
  UNION ALL SELECT 40, 'Sales', 'Madrid' FROM dual
  UNION ALL SELECT 50, 'Human Resources', 'Dublin' FROM dual
) s
ON (t.department_id = s.department_id)
WHEN MATCHED THEN
  UPDATE SET t.department_name = s.department_name,
             t.location        = s.location
WHEN NOT MATCHED THEN
  INSERT (department_id, department_name, location)
  VALUES (s.department_id, s.department_name, s.location);

-- Pass 1: seed employees without manager references. Oracle checks the
-- self-referencing foreign key per row, and MERGE does not guarantee source
-- order, so managers must exist before the links are set.
MERGE INTO oracledock_demo.employees t
USING (
            SELECT 100 employee_id, 'Alice'  first_name, 'Morgan'  last_name,
                   'alice.morgan@example.com'  email, DATE '2015-03-02' hire_date,
                   145000 salary, 10 department_id FROM dual
  UNION ALL SELECT 110, 'Keiko', 'Sato',   'keiko.sato@example.com',   DATE '2016-11-14',  98000, 50 FROM dual
  UNION ALL SELECT 108, 'Ines',  'Rossi',  'ines.rossi@example.com',   DATE '2017-05-22', 102000, 40 FROM dual
  UNION ALL SELECT 106, 'Grace', 'Hopper', 'grace.hopper@example.com', DATE '2018-01-08', 132000, 30 FROM dual
  UNION ALL SELECT 104, 'Emma',  'Fischer','emma.fischer@example.com', DATE '2018-09-03', 118000, 20 FROM dual
  UNION ALL SELECT 101, 'Ben',   'Carter', 'ben.carter@example.com',   DATE '2019-02-18', 126000, 10 FROM dual
  UNION ALL SELECT 102, 'Carla', 'Diaz',   'carla.diaz@example.com',   DATE '2020-06-01',  92000, 10 FROM dual
  UNION ALL SELECT 103, 'David', 'Evans',  'david.evans@example.com',  DATE '2021-03-15',  88000, 10 FROM dual
  UNION ALL SELECT 105, 'Farid', 'Ghani',  'farid.ghani@example.com',  DATE '2021-08-09',  84000, 20 FROM dual
  UNION ALL SELECT 107, 'Hiro',  'Tanaka', 'hiro.tanaka@example.com',  DATE '2022-01-24',  79000, 30 FROM dual
  UNION ALL SELECT 109, 'Jonas', 'Berg',   'jonas.berg@example.com',   DATE '2022-05-30',  76000, 40 FROM dual
  UNION ALL SELECT 111, 'Liam',  'O''Neill','liam.oneill@example.com', DATE '2023-04-11',  71000, 50 FROM dual
) s
ON (t.employee_id = s.employee_id)
WHEN MATCHED THEN
  UPDATE SET t.first_name    = s.first_name,
             t.last_name     = s.last_name,
             t.email         = s.email,
             t.hire_date     = s.hire_date,
             t.salary        = s.salary,
             t.department_id = s.department_id
WHEN NOT MATCHED THEN
  INSERT (employee_id, first_name, last_name, email, hire_date, salary, department_id, manager_id)
  VALUES (s.employee_id, s.first_name, s.last_name, s.email, s.hire_date, s.salary, s.department_id, NULL);

-- Pass 2: now that every employee exists, set the reporting lines.
UPDATE oracledock_demo.employees t
SET t.manager_id = (
  SELECT m.employee_id
  FROM oracledock_demo.employees m
  WHERE m.email = CASE t.email
    WHEN 'keiko.sato@example.com'   THEN 'alice.morgan@example.com'
    WHEN 'ines.rossi@example.com'   THEN 'alice.morgan@example.com'
    WHEN 'grace.hopper@example.com' THEN 'alice.morgan@example.com'
    WHEN 'emma.fischer@example.com' THEN 'alice.morgan@example.com'
    WHEN 'ben.carter@example.com'   THEN 'alice.morgan@example.com'
    WHEN 'carla.diaz@example.com'   THEN 'ben.carter@example.com'
    WHEN 'david.evans@example.com'  THEN 'ben.carter@example.com'
    WHEN 'farid.ghani@example.com'  THEN 'emma.fischer@example.com'
    WHEN 'hiro.tanaka@example.com'  THEN 'grace.hopper@example.com'
    WHEN 'jonas.berg@example.com'   THEN 'ines.rossi@example.com'
    WHEN 'liam.oneill@example.com'  THEN 'keiko.sato@example.com'
  END
)
WHERE t.email IN (
  'keiko.sato@example.com','ines.rossi@example.com','grace.hopper@example.com',
  'emma.fischer@example.com','ben.carter@example.com','carla.diaz@example.com',
  'david.evans@example.com','farid.ghani@example.com','hiro.tanaka@example.com',
  'jonas.berg@example.com','liam.oneill@example.com'
);

UPDATE oracledock_demo.employees SET manager_id = NULL
WHERE email = 'alice.morgan@example.com';

MERGE INTO oracledock_demo.projects t
USING (
            SELECT 1000 project_id, 'Atlas Platform'   project_name, 10 department_id,
                   'ACTIVE'    status, 480000 budget, DATE '2024-01-15' start_date, CAST(NULL AS DATE) end_date FROM dual
  UNION ALL SELECT 1001, 'Ledger Refresh',   20, 'PLANNED',   250000, DATE '2026-01-05', NULL FROM dual
  UNION ALL SELECT 1002, 'Vision Lab',       30, 'ACTIVE',    320000, DATE '2024-09-01', NULL FROM dual
  UNION ALL SELECT 1003, 'EMEA Rollout',     40, 'COMPLETED', 150000, DATE '2023-03-01', DATE '2024-02-29' FROM dual
  UNION ALL SELECT 1004, 'People Portal',    50, 'ON_HOLD',    90000, DATE '2025-05-12', NULL FROM dual
  UNION ALL SELECT 1005, 'Data Lake',        30, 'PLANNED',   275000, DATE '2026-04-01', NULL FROM dual
) s
ON (t.project_id = s.project_id)
WHEN MATCHED THEN
  UPDATE SET t.project_name  = s.project_name,
             t.department_id = s.department_id,
             t.status        = s.status,
             t.budget        = s.budget,
             t.start_date    = s.start_date,
             t.end_date      = s.end_date
WHEN NOT MATCHED THEN
  INSERT (project_id, project_name, department_id, status, budget, start_date, end_date)
  VALUES (s.project_id, s.project_name, s.department_id, s.status, s.budget, s.start_date, s.end_date);

MERGE INTO oracledock_demo.employee_projects t
USING (
            SELECT 101 employee_id, 1000 project_id, 'ARCHITECT'  role, 60 allocated_pct, DATE '2024-01-15' assigned_on FROM dual
  UNION ALL SELECT 102, 1000, 'DEVELOPER',    80, DATE '2024-02-01' FROM dual
  UNION ALL SELECT 100, 1000, 'SPONSOR',      10, DATE '2024-01-15' FROM dual
  UNION ALL SELECT 104, 1001, 'SPONSOR',      20, DATE '2025-11-03' FROM dual
  UNION ALL SELECT 105, 1001, 'ANALYST',      50, DATE '2025-11-10' FROM dual
  UNION ALL SELECT 106, 1002, 'LEAD',         70, DATE '2024-09-01' FROM dual
  UNION ALL SELECT 103, 1002, 'RESEARCHER',   90, DATE '2024-09-15' FROM dual
  UNION ALL SELECT 107, 1005, 'ENGINEER',     40, DATE '2026-01-12' FROM dual
  UNION ALL SELECT 108, 1003, 'LEAD',         25, DATE '2023-03-01' FROM dual
  UNION ALL SELECT 109, 1003, 'ANALYST',      35, DATE '2023-04-03' FROM dual
  UNION ALL SELECT 110, 1004, 'LEAD',         45, DATE '2025-05-12' FROM dual
  UNION ALL SELECT 111, 1004, 'ANALYST',      50, DATE '2025-06-02' FROM dual
) s
ON (t.employee_id = s.employee_id AND t.project_id = s.project_id)
WHEN MATCHED THEN
  UPDATE SET t.role          = s.role,
             t.allocated_pct = s.allocated_pct,
             t.assigned_on   = s.assigned_on
WHEN NOT MATCHED THEN
  INSERT (employee_id, project_id, role, allocated_pct, assigned_on)
  VALUES (s.employee_id, s.project_id, s.role, s.allocated_pct, s.assigned_on);

COMMIT;

DECLARE
  v_employees  NUMBER;
  v_departments NUMBER;
  v_projects   NUMBER;
  v_assignments NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_departments FROM oracledock_demo.departments;
  SELECT COUNT(*) INTO v_employees   FROM oracledock_demo.employees;
  SELECT COUNT(*) INTO v_projects    FROM oracledock_demo.projects;
  SELECT COUNT(*) INTO v_assignments FROM oracledock_demo.employee_projects;
  DBMS_OUTPUT.PUT_LINE('departments=' || v_departments
    || ' employees=' || v_employees
    || ' projects=' || v_projects
    || ' assignments=' || v_assignments);
END;
/
