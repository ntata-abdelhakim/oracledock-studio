from __future__ import annotations

import pytest

from app import store


@pytest.fixture(scope="session", autouse=True)
def _isolated_state(tmp_path_factory):
    """Keep API/lifespan tests off the live SQLite file and signing key."""
    base = tmp_path_factory.mktemp("studio-state")
    old_db, old_key = store.DB_PATH, store.AUDIT_KEY_PATH
    store.DB_PATH = base / "studio.db"
    store.AUDIT_KEY_PATH = base / "audit_signing_key.pem"
    try:
        yield
    finally:
        store.DB_PATH, store.AUDIT_KEY_PATH = old_db, old_key
