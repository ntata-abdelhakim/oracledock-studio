# Database

## Instance topology

```
Container oracledock-oracle
  └── CDB  FREE                 (SYS, OS authentication)
        └── PDB  FREEPDB1       (SYSTEM, ORACLEDOCK_DEMO)
              ├── tablespace ORACLEDOCK_DATA   (64M, autoextend 16M, max 2G)
              └── schema     ORACLEDOCK_DEMO
```

- Service name: `FREEPDB1`
- Character set: `AL32UTF8`
- Datafiles: `/opt/oracle/oradata/FREE/FREEPDB1/oracledock_data01.dbf` (new
  tablespace) plus the image's default `USERS`/`SYSTEM`/`SYSAUX` files
- Archivelog mode: off (v1 scope)

## Entity-relationship model

```mermaid
erDiagram
    DEPARTMENTS ||--o{ EMPLOYEES : employs
    DEPARTMENTS ||--o{ PROJECTS : owns
    EMPLOYEES   ||--o{ EMPLOYEES : manages
    EMPLOYEES   ||--o{ EMPLOYEE_PROJECTS : assigned
    PROJECTS    ||--o{ EMPLOYEE_PROJECTS : includes

    DEPARTMENTS {
        NUMBER department_id PK
        VARCHAR2 department_name UK
        VARCHAR2 location
        TIMESTAMP_TZ created_at
    }
    EMPLOYEES {
        NUMBER employee_id PK
        VARCHAR2 first_name
        VARCHAR2 last_name
        VARCHAR2 email UK
        DATE hire_date
        NUMBER salary
        NUMBER department_id FK
        NUMBER manager_id FK
    }
    PROJECTS {
        NUMBER project_id PK
        VARCHAR2 project_name UK
        NUMBER department_id FK
        VARCHAR2 status
        NUMBER budget
        DATE start_date
        DATE end_date
    }
    EMPLOYEE_PROJECTS {
        NUMBER employee_id PK,FK
        NUMBER project_id PK,FK
        VARCHAR2 role
        NUMBER allocated_pct
        DATE assigned_on
    }
    PERSISTENCE_LOG {
        NUMBER marker_id PK
        VARCHAR2 marker_value UK
        TIMESTAMP_TZ created_at
    }
```

`PERSISTENCE_LOG` is intentionally unrelated to the business model: it is the
volume-persistence evidence table.

## Object inventory

| Object | Type | Key constraints |
|---|---|---|
| `DEPARTMENTS` | table | PK, unique name |
| `EMPLOYEES` | table | PK, unique email, FK department, self-FK manager, salary >= 0, email LIKE `%@%` |
| `PROJECTS` | table | PK, unique name, FK department, status domain, budget >= 0, date order |
| `EMPLOYEE_PROJECTS` | table | composite PK, two FKs, allocation 0-100 |
| `PERSISTENCE_LOG` | table | identity PK, unique marker |
| `IX_EMPLOYEES_DEPARTMENT` | index | department lookups |
| `IX_EMPLOYEES_MANAGER` | index | hierarchy walks |
| `IX_EMPLOYEES_NAME` | index | name search |
| `IX_PROJECTS_DEPARTMENT` | index | department roll-ups |
| `IX_PROJECTS_STATUS` | index | status filters |
| `IX_EP_PROJECT` | index | reverse assignment lookup |

## Privilege model

`ORACLEDOCK_DEMO` is a **local PDB user**, not a DBA:

```
CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE VIEW,
CREATE PROCEDURE, CREATE TRIGGER, CREATE TYPE, CREATE SYNONYM
```

plus `QUOTA UNLIMITED ON ORACLEDOCK_DATA` and
`DEFAULT TABLESPACE ORACLEDOCK_DATA`.

It has no `DBA`, `RESOURCE`, `UNLIMITED TABLESPACE`, `SELECT ANY TABLE`, or
`CREATE USER`. All DDL during initialization runs as SYSDBA; the demo account
only owns its objects.

## Initialization sequence

The image ships a prebuilt database, so the first-creation `setup` hook never
runs. `database/init/00_bootstrap.sh` is instead **sourced** by the image's
`runUserScripts.sh` from the `startup` hook on every container start. It:

1. validates `DEMO_SCHEMA` and `DEMO_SCHEMA_PASSWORD`;
2. loops (max 5 min) until `SELECT 1 FROM dual` succeeds as SYSDBA;
3. waits (max 5 min) until `FREEPDB1` is `READ WRITE`;
4. writes a 0600 temp SQL file that creates or updates the demo user and grants
   privileges (no password on a command line);
5. skips the SQL modules when `PERSISTENCE_LOG` already exists (`FORCE_INIT=1`
   forces a re-apply);
6. executes each module with `sqlplus -s -L / as sysdba @file`;
7. fails the container startup if any step returns non-zero.

Because the file is sourced, it avoids `set -e` (which would leak into the
image's startup shell) and avoids a success-path `exit` (which would abort the
image's startup). Failure paths call `exit 1` deliberately.

## SQL modules

| File | Contents | Re-run behaviour |
|---|---|---|
| `01_create_schema.sql` | Tablespace `ORACLEDOCK_DATA`, default tablespace + quota | Existence-checked via `DBA_TABLESPACES`; `ALTER USER` is idempotent |
| `02_create_tables.sql` | Five tables, all constraints | DDL wrapped in `EXECUTE IMMEDIATE`, `ORA-00955` tolerated |
| `03_insert_sample_data.sql` | 5 departments, 12 employees, 6 projects, 12 assignments | `MERGE` on primary keys: no duplicates; reporting lines are set in a second `UPDATE` pass (per-row self-FK) |
| `04_create_indexes.sql` | Six application indexes | `ORA-00955` tolerated |
| `05_verification.sql` | ~15 assertions + three report queries | Raises `ORA-20010/20011` on mismatch |

### SQL*Plus conventions used

Each module starts with:

```sql
SET DEFINE OFF                     -- keep 'Research & Development' literal
SET SERVEROUTPUT ON SIZE UNLIMITED
SET FEEDBACK OFF
SET VERIFY OFF
WHENEVER SQLERROR EXIT FAILURE     -- propagate failures to the shell
ALTER SESSION SET CONTAINER = FREEPDB1;
```

`CURRENT_SCHEMA` is **not** changed. Catalog assertions therefore use
`ALL_TABLES`, `ALL_CONSTRAINTS`, `ALL_INDEXES`, `DBA_USERS`, `DBA_TABLESPACES`
with `owner = 'ORACLEDOCK_DEMO'`, not `USER_*` views (which would describe SYS).

## Seed data

- **Departments**: Engineering (London), Finance (Paris), Research & Development
  (Berlin), Sales (Madrid), Human Resources (Dublin).
- **Employees**: 12 people, one CEO (`employee_id 100`, `manager_id NULL`),
  managers for each department, and an apostrophe surname (`O''Neill`) to
  exercise quoting.
- **Projects**: six projects covering all four status values and budgets
  90,000-480,000.
- **Assignments**: 12 rows with roles and allocation percentages 10-90.

Counts are asserted by both `05_verification.sql` and
`tests/test_initialization.py`.

## Useful queries

```sql
-- as ORACLEDOCK_DEMO
SELECT d.department_name, COUNT(e.employee_id) AS headcount
  FROM departments d
  LEFT JOIN employees e ON e.department_id = d.department_id
 GROUP BY d.department_name;

SELECT p.project_name, d.department_name, p.status, p.budget
  FROM projects p JOIN departments d USING (department_id)
 ORDER BY p.budget DESC;

SELECT e.last_name, m.last_name AS manager
  FROM employees e LEFT JOIN employees m ON m.employee_id = e.manager_id
 ORDER BY e.employee_id;
```

```sql
-- as SYSDBA inside the container
ALTER SESSION SET CONTAINER = FREEPDB1;
SELECT tablespace_name, status FROM dba_tablespaces WHERE tablespace_name = 'ORACLEDOCK_DATA';
SELECT table_name, num_rows FROM all_tables WHERE owner = 'ORACLEDOCK_DEMO';
SELECT * FROM dba_ts_quotas WHERE username = 'ORACLEDOCK_DEMO';
```

## Storage growth

| Segment | Initial | Autoextend |
|---|---|---|
| `ORACLEDOCK_DATA` | 64 MiB | +16 MiB, max 2 GiB |
| `SYSTEM`/`SYSAUX`/`USERS` | image defaults | image defaults |
| Redo/undo | image defaults | bounded by disk |

Total steady-state footprint: roughly 4-6 GB on the volume. Disk planning
assumes 15-20 GB free to absorb image extraction plus database growth.

## Deliberate omissions (v1)

- No archivelog mode, RMAN, Data Guard or RAC.
- No scheduler jobs, triggers or PL/SQL business logic beyond DDL guards.
- No APEX/ORDS: scope is the database platform, not an application layer.
- Legacy schemas inside the stopped containers are not migrated.
