from __future__ import annotations

import sqlite3

from app import store


def test_job_result_round_trips_as_structured_json(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "studio.db")
    store.init_db()

    job = store.create_job("backup", {})
    store.update_job(
        job["id"],
        status="succeeded",
        result={"ok": True, "summary": "Backup complete", "timed_out": False},
    )

    loaded = store.get_job(job["id"])
    assert loaded is not None
    assert loaded["result"] == {
        "ok": True,
        "summary": "Backup complete",
        "timed_out": False,
    }


def test_init_db_migrates_jobs_table_with_result_column(monkeypatch, tmp_path) -> None:
    db_path = tmp_path / "legacy.db"
    monkeypatch.setattr(store, "DB_PATH", db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE jobs (id TEXT PRIMARY KEY, kind TEXT NOT NULL, params TEXT NOT NULL, "
            "status TEXT NOT NULL, exit_code INTEGER, output TEXT NOT NULL DEFAULT '', "
            "created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, error TEXT)"
        )

    store.init_db()

    with sqlite3.connect(db_path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    assert "result" in columns
