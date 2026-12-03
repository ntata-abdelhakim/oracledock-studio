from __future__ import annotations

import json

from app import jobs


def test_backup_result_parses_marker_and_checksum() -> None:
    checksum = "a" * 64
    lines = [
        f"backup: checksum {checksum}  oracledock_demo.dmp",
        "BACKUP_OK dump=/opt/oracle/backups/oracledock_demo.dmp bytes=688128 "
        "log=/opt/oracle/backups/oracledock_demo.log",
    ]

    result = jobs.build_result("backup", lines, "succeeded", 0, False, 1500, 1800)

    assert result["ok"] is True
    assert result["type"] == "backup"
    assert result["dump"]["name"] == "oracledock_demo.dmp"
    assert result["dump"]["bytes"] == 688128
    assert result["dump"]["checksum"] == checksum
    assert "Backup complete" in result["summary"]


def test_restore_result_parses_per_table_manifest() -> None:
    manifest = {
        "format": "oracledock-restore-manifest/1",
        "ok": True,
        "source": "ORACLEDOCK_DEMO",
        "target": "ORACLEDOCK_DEMO_RESTORE",
        "verified_tables": 5,
        "target_tables": 5,
        "target_rows": 39,
        "tables": [{"name": "EMPLOYEES", "source_rows": 12, "target_rows": 12, "match": True}],
        "missing_tables": [],
        "row_mismatches": [],
        "extra_tables": [],
        "error": None,
    }
    lines = [
        "RESTORE_PROOF " + json.dumps(manifest),
        "RESTORE_OK target=ORACLEDOCK_DEMO_RESTORE src_rows=12 dst_rows=12",
    ]

    result = jobs.build_result("restore", lines, "succeeded", 0, False, 5000, 3600)

    assert result["ok"] is True
    assert result["target"] == "ORACLEDOCK_DEMO_RESTORE"
    assert result["manifest"] == manifest
    assert result["summary"] == "Restore verified: 5/5 tables · 39 rows"


def test_timed_out_result_is_failed() -> None:
    result = jobs.build_result("restore", [], "failed", None, True, 100, 3600)

    assert result["ok"] is False
    assert result["timed_out"] is True
    assert result["summary"] == "Timed out after 3600s"


def test_restore_command_includes_selected_dump() -> None:
    commands = jobs.build_commands("restore", {"dump": "oracledock_demo.dmp"})

    assert commands[0][-2:] == ["-DumpFile", "oracledock_demo.dmp"]


def test_every_job_kind_has_a_timeout() -> None:
    assert jobs.KINDS == set(jobs.JOB_TIMEOUTS)
