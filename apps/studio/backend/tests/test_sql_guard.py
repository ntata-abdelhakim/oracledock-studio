from __future__ import annotations

import pytest

from app.sql_guard import MAX_SQL_LENGTH, SqlGuardError, validate_select


@pytest.mark.parametrize(
    "sql_text",
    [
        "SELECT department_id, department_name FROM departments",
        "  SELECT 1 FROM dual;  ",
        "SELECT * FROM employees WHERE salary > 90000 ORDER BY salary DESC",
        "SELECT d.department_name, COUNT(e.employee_id) FROM departments d "
        "JOIN employees e ON e.department_id = d.department_id GROUP BY d.department_name",
        "WITH heads AS (SELECT * FROM employees WHERE manager_id IS NULL) SELECT * FROM heads",
        "SELECT department_id FROM employees UNION SELECT department_id FROM projects",
        "SELECT department_id FROM employees INTERSECT SELECT department_id FROM projects",
        "SELECT department_id FROM employees MINUS SELECT department_id FROM projects",
        "SELECT employee_id FROM employees WHERE department_id IN "
        "(SELECT department_id FROM departments WHERE location = 'London')",
    ],
)
def test_accepts_read_only_statements(sql_text: str) -> None:
    validated = validate_select(sql_text)
    assert validated
    assert not validated.endswith(";")


@pytest.mark.parametrize(
    "sql_text",
    [
        "",
        "   ",
        "INSERT INTO employees (employee_id) VALUES (1)",
        "UPDATE employees SET salary = salary * 2",
        "DELETE FROM employees",
        "MERGE INTO employees e USING dual ON (1 = 1) WHEN MATCHED THEN UPDATE SET e.salary = 1",
        "CREATE TABLE evil (id NUMBER)",
        "DROP TABLE employees",
        "TRUNCATE TABLE employees",
        "ALTER SESSION SET CONTAINER = FREEPDB1",
        "GRANT DBA TO ORACLEDOCK_DEMO",
        "COMMIT",
        "BEGIN NULL; END;",
        "SELECT * FROM employees FOR UPDATE",
        "SELECT * INTO copied_employees FROM employees",
        "SELECT 1 FROM dual; SELECT 2 FROM dual",
        "SELECT 1 FROM dual; DELETE FROM employees",
        "SELECT 'unterminated FROM dual",
    ],
)
def test_rejects_non_read_only_or_ambiguous_input(sql_text: str) -> None:
    with pytest.raises(SqlGuardError):
        validate_select(sql_text)


def test_rejects_oversized_sql() -> None:
    with pytest.raises(SqlGuardError, match="longer than"):
        validate_select("SELECT " + "a" * MAX_SQL_LENGTH)


def test_strips_leading_and_trailing_whitespace_and_semicolons() -> None:
    assert validate_select("  SELECT 1 FROM dual;  ") == "SELECT 1 FROM dual"
    assert validate_select("SELECT 1 FROM dual;;") == "SELECT 1 FROM dual"
