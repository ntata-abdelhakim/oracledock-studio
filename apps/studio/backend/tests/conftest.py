from __future__ import annotations

import os

import pytest

from app import auth, store


@pytest.fixture(scope="session", autouse=True)
def _isolated_state(tmp_path_factory):
    """Keep API/lifespan tests off the live SQLite file and signing key."""
    base = tmp_path_factory.mktemp("studio-state")
    old_db, old_key = store.DB_PATH, store.AUDIT_KEY_PATH
    store.DB_PATH = base / "studio.db"
    store.AUDIT_KEY_PATH = base / "audit_signing_key.pem"
    # Deterministic, test-only credentials. The empty hash forces the
    # plaintext fallback instead of any hash configured in the real .env.
    os.environ["STUDIO_ADMIN_USER"] = "admin"
    os.environ["STUDIO_ADMIN_PASSWORD"] = "test-password"
    os.environ["STUDIO_ADMIN_PASSWORD_HASH"] = ""
    auth.reset_rate_limits()
    try:
        yield
    finally:
        store.DB_PATH, store.AUDIT_KEY_PATH = old_db, old_key


def login(client) -> None:
    """Authenticate a TestClient so protected routes stay covered."""
    response = client.post(
        "/api/auth/login",
        json={
            "username": os.environ["STUDIO_ADMIN_USER"],
            "password": os.environ["STUDIO_ADMIN_PASSWORD"],
        },
    )
    assert response.status_code == 200, response.text
