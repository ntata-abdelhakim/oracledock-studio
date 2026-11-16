"""Backup and restore proof.

Opt-in because it writes files and creates a second schema: set
ORACLEDOCK_RUN_BACKUP_TESTS=1 (scripts/test.ps1 -IncludeBackupRestore).

The restore always goes to ORACLEDOCK_DEMO_RESTORE; the live schema is
never replaced by the test suite.
"""

from __future__ import annotations

import unittest

import db_helpers


class BackupRestoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not db_helpers.env_flag("ORACLEDOCK_RUN_BACKUP_TESTS"):
            raise unittest.SkipTest(
                "set ORACLEDOCK_RUN_BACKUP_TESTS=1 "
                "(or use scripts/test.ps1 -IncludeBackupRestore)"
            )
        if not db_helpers.docker_available():
            raise unittest.SkipTest("docker CLI not available")
        db_helpers.require_healthy()

    def test_backup_then_restore(self):
        backup = db_helpers.compose(
            "exec", "-T", db_helpers.COMPOSE_SERVICE,
            "bash", "/opt/oracle/scripts/db/backup.sh",
            timeout=db_helpers.DEFAULT_TIMEOUT,
        )
        self.assertEqual(backup.returncode, 0, backup.stderr + backup.stdout)
        backup_info = db_helpers.parse_kv_line(backup.stdout, "BACKUP_OK")
        self.assertTrue(backup_info, f"no BACKUP_OK line in output:\n{backup.stdout}")
        self.assertGreater(int(backup_info.get("bytes", "0")), 0)
        dump_path = backup_info["dump"]
        print(f"[backup] {dump_path}")

        restore = db_helpers.compose(
            "exec", "-T", db_helpers.COMPOSE_SERVICE,
            "bash", "/opt/oracle/scripts/db/restore.sh", dump_path.rsplit("/", 1)[-1],
            timeout=db_helpers.DEFAULT_TIMEOUT,
        )
        self.assertEqual(restore.returncode, 0, restore.stderr + restore.stdout)
        restore_info = db_helpers.parse_kv_line(restore.stdout, "RESTORE_OK")
        self.assertTrue(restore_info, f"no RESTORE_OK line in output:\n{restore.stdout}")
        print(f"[restore] {restore_info}")

        self.assertEqual(restore_info.get("target"), "ORACLEDOCK_DEMO_RESTORE")
        self.assertGreaterEqual(int(restore_info.get("dst_tables", "0")), 5)
        self.assertGreaterEqual(int(restore_info.get("dst_rows", "0")), 12)
        self.assertEqual(
            restore_info.get("src_rows"),
            restore_info.get("dst_rows"),
            "restored row count differs from the source schema",
        )


if __name__ == "__main__":
    unittest.main()
