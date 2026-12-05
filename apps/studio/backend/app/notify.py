from __future__ import annotations

import json
import threading
import urllib.request
from typing import Any
from urllib.parse import urlparse

from app import store
from app.config import settings

_TIMEOUT_SECONDS = 5


def _webhook_url() -> str:
    return str(getattr(settings, "notify_webhook", "") or "").strip()


def _payload(job_id: str, kind: str, status: str, result: dict[str, Any] | None) -> dict[str, Any]:
    result = result or {}
    return {
        "event": "job.finished",
        "job_id": job_id,
        "kind": kind,
        "status": status,
        "summary": result.get("summary"),
        "duration_ms": result.get("duration_ms"),
        "finished_at": store.now(),
    }


def _post(url: str, payload: dict[str, Any]) -> None:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
        response.read()


def _deliver(url: str, payload: dict[str, Any]) -> None:
    try:
        _post(url, payload)
    except Exception as exc:  # webhook is best-effort; never fail a job for it
        try:
            store.add_audit("notify.failed", "error", f"{exc}"[:300])
        except Exception:
            pass


def notify_job(job_id: str, kind: str, status: str, result: dict[str, Any] | None = None) -> None:
    """Best-effort webhook notification for a terminal job status.

    Runs on a daemon thread so a slow or unreachable endpoint cannot stall
    the single job worker. Disabled unless ORACLEDOCK_NOTIFY_WEBHOOK is set
    to an http(s) URL.
    """
    url = _webhook_url()
    if not url:
        return
    if urlparse(url).scheme not in {"http", "https"}:
        return
    payload = _payload(job_id, kind, status, result)
    threading.Thread(
        target=_deliver,
        args=(url, payload),
        name=f"studio-notify-{job_id}",
        daemon=True,
    ).start()
