"""Schema, constraint, index and seed-data verification.

These assertions independently re-check what database/init/sql/05_verification.sql
enforces during bootstrap. Every catalog query uses USER_* views, so the test
also proves that the demonstration account has the privileges it needs.
"""

from __future__ import annotations

import unittest
import uuid

import db_helpers

EXPECTED_TABLES = {
    "DEPARTMENTS",
    "EMPLOYEES",
    "PROJECTS",
    "EMPLOYEE_PROJECTS",
    "PERSISTENCE_LOG",
}


class InitializationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = db_helpers.connect(retries=6, delay_seconds=5)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def query(self, sql: str, parameters=None):
        with self.conn.cursor() as cursor:
            cursor.execute(sql, parameters or {})
            return cursor.fetchall()

    def scalar(self, sql: str, parameters=None):
        rows = self.query(sql, parameters)
        return rows[0][0] if rows else None

    def test_expected_tables_exist(self):
        rows = self.query("SELECT table_name FROM user_tables")
        actual = {row[0] for row in rows}
        self.assertTrue(
            EXPECTED_TABLES.issubset(actual),
            f"missing tables: {sorted(EXPECTED_TABLES - actual)}",
        )

    def test_primary_keys_are_enabled(self):
        count = self.scalar(
            "SELECT COUNT(*) FROM user_constraints "
            "WHERE constraint_type = 'P' AND status = 'ENABLED'"
        )
        self.assertGreaterEqual(count, 5)

    def test_foreign_keys_are_enabled(self):
        count = self.scalar(
            "SELECT COUNT(*) FROM user_constraints "
            "WHERE constraint_type = 'R' AND status = 'ENABLED'"
        )
        self.assertGreaterEqual(count, 5)

    def test_application_indexes_exist(self):
        count = self.scalar(
            "SELECT COUNT(*) FROM user_indexes "
            "WHERE index_name LIKE 'IX\\_%' ESCAPE '\\'"
        )
        self.assertGreaterEqual(count, 5)

    def test_seed_row_counts(self):
        minimums = {
            "DEPARTMENTS": 5,
            "EMPLOYEES": 12,
            "PROJECTS": 6,
            "EMPLOYEE_PROJECTS": 12,
        }
        for table, minimum in minimums.items():
            with self.subTest(table=table):
                count = self.scalar(f"SELECT COUNT(*) FROM {table}")
                self.assertGreaterEqual(count, minimum)

    def test_employee_department_join(self):
        count = self.scalar(
            "SELECT COUNT(*) FROM employees e "
            "JOIN departments d ON d.department_id = e.department_id"
        )
        self.assertGreaterEqual(count, 12)

    def test_ampersand_literal_preserved(self):
        count = self.scalar(
            "SELECT COUNT(*) FROM departments WHERE department_name = 'Research & Development'"
        )
        self.assertEqual(count, 1)

    def test_demo_schema_uses_dedicated_tablespace(self):
        self.assertEqual(
            self.scalar("SELECT default_tablespace FROM user_users"),
            "ORACLEDOCK_DATA",
        )

    def test_management_hierarchy_is_intact(self):
        orphans = self.scalar(
            "SELECT COUNT(*) FROM employees e "
            "WHERE e.manager_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM employees m WHERE m.employee_id = e.manager_id)"
        )
        self.assertEqual(orphans, 0)

    def test_persistence_log_is_usable(self):
        marker = "init-check-" + uuid.uuid4().hex
        with self.conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO persistence_log (marker_value) VALUES (:marker)",
                marker=marker,
            )
            self.conn.commit()
            cursor.execute(
                "SELECT COUNT(*) FROM persistence_log WHERE marker_value = :marker",
                marker=marker,
            )
            self.assertEqual(cursor.fetchone()[0], 1)
            cursor.execute(
                "DELETE FROM persistence_log WHERE marker_value = :marker", marker=marker
            )
            self.conn.commit()


if __name__ == "__main__":
    unittest.main()
