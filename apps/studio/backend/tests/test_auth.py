"""Authentication and session tests for the operator console."""
from __future__ import annotations

import hashlib
import os

import pytest
from fastapi.testclient import TestClient

from app import auth, store
from app.config import settings
from app.main import app


@pytest.fixture(autouse=True)
def _reset_limits():
    auth.reset_rate_limits()
    yield
    auth.reset_rate_limits()


@pytest.fixture
def anon_client():
    with TestClient(app) as client:
        yield client


@pytest.fixture
def auth_client():
    with TestClient(app) as client:
        response = client.post(
            "/api/auth/login",
            json={
                "username": os.environ["STUDIO_ADMIN_USER"],
                "password": os.environ["STUDIO_ADMIN_PASSWORD"],
            },
        )
        assert response.status_code == 200, response.text
        yield client


def test_password_hash_round_trip() -> None:
    encoded = auth.hash_password("correct horse battery staple")
    assert encoded.startswith("scrypt$")
    assert auth.verify_password("correct horse battery staple", encoded)
    assert not auth.verify_password("wrong", encoded)
    assert not auth.verify_password("anything", "not-a-hash")


def test_cookie_secure_reads_the_documented_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STUDIO_COOKIE_SECURE", "1")
    assert auth.cookie_secure() is True
    monkeypatch.setenv("STUDIO_COOKIE_SECURE", "0")
    assert auth.cookie_secure() is False
    monkeypatch.delenv("STUDIO_COOKIE_SECURE", raising=False)
    assert auth.cookie_secure() == settings.session_cookie_secure


def test_auth_status_is_public_and_has_no_secrets(anon_client: TestClient) -> None:
    response = anon_client.get("/api/auth/status")
    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert body["username"] == os.environ["STUDIO_ADMIN_USER"]
    serialized = response.text.lower()
    assert "password" not in serialized
    assert "scrypt" not in serialized


def test_protected_routes_require_a_session(anon_client: TestClient) -> None:
    for path in ("/api/status", "/api/health", "/api/backups", "/api/monitoring/overview"):
        response = anon_client.get(path)
        assert response.status_code == 401, path
    assert anon_client.get("/api/healthz").status_code == 200


def test_login_sets_hardened_cookie_and_me_returns_user(auth_client: TestClient) -> None:
    set_cookie = auth_client.cookies.get(auth.COOKIE_NAME)
    assert set_cookie and len(set_cookie) > 30

    me = auth_client.get("/api/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["username"] == os.environ["STUDIO_ADMIN_USER"]
    assert body["role"] == "Administrator"
    assert body["session"]["expires_at"]

    # Cookie attributes are applied by the login response; repeat the call so
    # the header is visible instead of only the cookie jar.
    with TestClient(app) as fresh:
        login = fresh.post(
            "/api/auth/login",
            json={
                "username": os.environ["STUDIO_ADMIN_USER"],
                "password": os.environ["STUDIO_ADMIN_PASSWORD"],
            },
        )
    header = login.headers.get("set-cookie", "").lower()
    assert "httponly" in header
    assert "samesite=lax" in header
    assert "path=/" in header


def test_session_tokens_are_hashed_at_rest(auth_client: TestClient) -> None:
    token = auth_client.cookies.get(auth.COOKIE_NAME)
    assert token
    with store._connect() as conn:
        rows = conn.execute("SELECT token_hash FROM auth_sessions").fetchall()
    stored = {row[0] for row in rows}
    assert token not in stored
    assert hashlib.sha256(token.encode()).hexdigest() in stored


def test_wrong_password_is_rejected_and_audited(anon_client: TestClient) -> None:
    response = anon_client.post(
        "/api/auth/login",
        json={"username": os.environ["STUDIO_ADMIN_USER"], "password": "definitely-wrong"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password."
    events = store.audit_page(limit=50, action="auth.login")["events"]
    assert any(event["status"] == "failed" for event in events)
    assert anon_client.get("/api/auth/me").status_code == 401


def test_logout_revokes_the_session(auth_client: TestClient) -> None:
    assert auth_client.get("/api/auth/me").status_code == 200
    logout = auth_client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert auth_client.get("/api/auth/me").status_code == 401
    assert auth_client.get("/api/status").status_code == 401


def test_repeated_failures_are_throttled(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STUDIO_LOGIN_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("STUDIO_LOGIN_WINDOW_SECONDS", "60")
    auth.reset_rate_limits()
    payload = {"username": os.environ["STUDIO_ADMIN_USER"], "password": "wrong"}
    for _ in range(3):
        assert anon_client.post("/api/auth/login", json=payload).status_code == 401
    blocked = anon_client.post("/api/auth/login", json=payload)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_login_fails_closed_when_unconfigured(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STUDIO_ADMIN_PASSWORD_HASH", "")
    monkeypatch.setenv("STUDIO_ADMIN_PASSWORD", "")
    auth.reset_rate_limits()
    response = anon_client.post(
        "/api/auth/login", json={"username": "admin", "password": "anything"}
    )
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"].lower()
