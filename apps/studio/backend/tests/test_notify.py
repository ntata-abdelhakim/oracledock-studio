from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from app import notify, store


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "studio.db")
    monkeypatch.setattr(store, "AUDIT_KEY_PATH", tmp_path / "audit_signing_key.pem")
    store.init_db()
    return tmp_path


class _Capture(BaseHTTPRequestHandler):
    bodies: list[dict] = []

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length") or 0)
        self.bodies.append(json.loads(self.rfile.read(length) or b"{}"))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):  # keep test output clean
        pass


@pytest.fixture
def webhook_server():
    _Capture.bodies = []
    server = HTTPServer(("127.0.0.1", 0), _Capture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/hook"
    server.shutdown()
    server.server_close()


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_notify_disabled_without_webhook(isolated, monkeypatch) -> None:
    monkeypatch.setattr(notify, "settings", SimpleNamespace(notify_webhook=""))
    notify.notify_job("job-1", "backup", "succeeded", {"summary": "ok"})
    time.sleep(0.2)
    assert _Capture.bodies == []


def test_notify_posts_terminal_status(isolated, monkeypatch, webhook_server) -> None:
    monkeypatch.setattr(notify, "settings", SimpleNamespace(notify_webhook=webhook_server))
    notify.notify_job("job-2", "backup", "failed", {"summary": "Job failed", "duration_ms": 1234})
    assert _wait_for(lambda: len(_Capture.bodies) == 1)
    payload = _Capture.bodies[0]
    assert payload["event"] == "job.finished"
    assert payload["job_id"] == "job-2"
    assert payload["kind"] == "backup"
    assert payload["status"] == "failed"
    assert payload["summary"] == "Job failed"
    assert payload["duration_ms"] == 1234


def test_notify_ignores_non_http_scheme(isolated, monkeypatch) -> None:
    monkeypatch.setattr(notify, "settings", SimpleNamespace(notify_webhook="ftp://example.com/hook"))
    before = len(_Capture.bodies)
    notify.notify_job("job-3", "backup", "succeeded", None)
    time.sleep(0.2)
    assert len(_Capture.bodies) == before


def test_notify_failure_is_audited_not_raised(isolated, monkeypatch) -> None:
    monkeypatch.setattr(
        notify, "settings", SimpleNamespace(notify_webhook="http://127.0.0.1:1/unreachable")
    )
    notify._deliver("http://127.0.0.1:1/unreachable", {"event": "job.finished"})
    events = store.list_audit(limit=50, action="notify.failed")
    assert events
