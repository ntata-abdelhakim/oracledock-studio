"""Connectivity, identity and container health checks."""

from __future__ import annotations

import json
import unittest

import db_helpers

EXPECTED_PDB = db_helpers.SERVICE.upper()
EXPECTED_USER = db_helpers.DEMO_SCHEMA.upper()


class DatabaseConnectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = db_helpers.connect(retries=6, delay_seconds=5)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_select_from_dual(self):
        with self.conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM dual")
            self.assertEqual(cursor.fetchone()[0], 1)

    def test_connected_as_demo_schema(self):
        with self.conn.cursor() as cursor:
            cursor.execute("SELECT USER FROM dual")
            self.assertEqual(cursor.fetchone()[0], EXPECTED_USER)

    def test_session_is_in_pluggable_database(self):
        with self.conn.cursor() as cursor:
            cursor.execute("SELECT SYS_CONTEXT('USERENV', 'CON_NAME') FROM dual")
            self.assertEqual(cursor.fetchone()[0].upper(), EXPECTED_PDB)

    def test_database_version_is_23_or_newer(self):
        with self.conn.cursor() as cursor:
            version = cursor.var(int)
            cursor.execute("BEGIN :v := DBMS_DB_VERSION.VERSION; END;", v=version)
            self.assertGreaterEqual(version.getvalue(), 23)

    def test_container_reports_healthy(self):
        if not db_helpers.docker_available():
            self.skipTest("docker CLI not available on this host")
        self.assertEqual(db_helpers.container_health(), "healthy")

    def test_port_is_bound_to_loopback_only(self):
        if not db_helpers.docker_available():
            self.skipTest("docker CLI not available on this host")
        result = db_helpers.docker(
            "inspect", db_helpers.CONTAINER_NAME,
            "--format", "{{json .NetworkSettings.Ports}}",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        ports = json.loads(result.stdout)
        bindings = ports.get("1521/tcp") or []
        self.assertTrue(bindings, "container does not publish 1521/tcp")
        for binding in bindings:
            self.assertEqual(
                binding.get("HostIp"), "127.0.0.1",
                "database must not be reachable from the network",
            )


if __name__ == "__main__":
    unittest.main()
