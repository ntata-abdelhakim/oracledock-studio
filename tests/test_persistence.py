"""Volume persistence proof.

Opt-in because it restarts the container: set ORACLEDOCK_RUN_PERSISTENCE=1
(scripts/test.ps1 -IncludePersistence does this).

Flow:
  1. assert the data directory is a named volume, not a bind mount
  2. insert a unique marker row and commit
  3. `docker compose up -d --force-recreate` (new container, same volume)
  4. wait for the healthcheck
  5. reconnect and prove the marker survived

The named volume is never deleted by any code path in this repository.
"""

from __future__ import annotations

import json
import unittest
import uuid

import db_helpers


class PersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not db_helpers.env_flag("ORACLEDOCK_RUN_PERSISTENCE"):
            raise unittest.SkipTest(
                "set ORACLEDOCK_RUN_PERSISTENCE=1 (or use scripts/test.ps1 -IncludePersistence)"
            )
        if not db_helpers.docker_available():
            raise unittest.SkipTest("docker CLI not available")
        db_helpers.require_healthy()

    def test_data_directory_is_a_named_volume(self):
        result = db_helpers.docker(
            "inspect", db_helpers.CONTAINER_NAME, "--format", "{{json .Mounts}}"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        mounts = json.loads(result.stdout)
        data_mounts = [m for m in mounts if m.get("Destination") == "/opt/oracle/oradata"]
        self.assertEqual(len(data_mounts), 1, "expected exactly one /opt/oracle/oradata mount")
        mount = data_mounts[0]
        self.assertEqual(mount.get("Type"), "volume")
        self.assertEqual(mount.get("Name"), db_helpers.VOLUME_NAME)

    def test_marker_survives_force_recreate(self):
        marker = "persistence-" + uuid.uuid4().hex
        print(f"[persistence] marker={marker}")

        conn = db_helpers.connect(retries=6, delay_seconds=5)
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO persistence_log (marker_value) VALUES (:marker)",
                    marker=marker,
                )
                conn.commit()
        finally:
            conn.close()

        before = db_helpers.container_state()
        old_container_id = before.get("Id") if before else None
        self.assertTrue(old_container_id)

        print("[persistence] recreating container with --force-recreate ...")
        result = db_helpers.compose(
            "up", "-d", "--force-recreate", timeout=db_helpers.DEFAULT_TIMEOUT
        )
        self.assertEqual(result.returncode, 0, result.stderr)

        health = db_helpers.wait_for_health()
        self.assertEqual(health, "healthy", f"container did not become healthy ({health})")

        after = db_helpers.container_state()
        new_container_id = after.get("Id") if after else None
        self.assertTrue(new_container_id)
        self.assertNotEqual(
            old_container_id, new_container_id, "container was not actually recreated"
        )

        volume = db_helpers.docker("volume", "inspect", db_helpers.VOLUME_NAME)
        self.assertEqual(volume.returncode, 0, "data volume disappeared")

        conn = db_helpers.connect(retries=12, delay_seconds=5)
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM persistence_log WHERE marker_value = :marker",
                    marker=marker,
                )
                count = cursor.fetchone()[0]
        finally:
            conn.close()

        self.assertEqual(count, 1, "marker did not survive container recreation")


if __name__ == "__main__":
    unittest.main()
