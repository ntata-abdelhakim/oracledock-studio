"""Console authentication.

A single administrator account protects every API route. Credentials are read
from ``.env`` at request time so the backend can be restarted without
rebuilding. Passwords are verified against a scrypt hash; a plaintext
``STUDIO_ADMIN_PASSWORD`` is accepted only as a local development fallback.

Sessions are opaque random tokens. Only the SHA-256 digest of a token is stored
in SQLite, so a leaked database cannot be replayed as a live cookie.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, Request, Response, status

from app import store
from app.config import settings

COOKIE_NAME = "studio_session"
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


# ---------------------------------------------------------------------------
# Credential configuration
# ---------------------------------------------------------------------------
def admin_username() -> str:
    value = os.environ.get("STUDIO_ADMIN_USER", settings.admin_user).strip()
    return value or "admin"


def _configured_hash() -> str:
    return os.environ.get(
        "STUDIO_ADMIN_PASSWORD_HASH", settings.admin_password_hash
    ).strip()


def _configured_plaintext() -> str:
    return os.environ.get("STUDIO_ADMIN_PASSWORD", settings.admin_password)


def credentials_configured() -> bool:
    return bool(_configured_hash() or _configured_plaintext())


def session_ttl_hours() -> int:
    try:
        return max(1, int(os.environ.get("STUDIO_SESSION_HOURS", settings.session_ttl_hours)))
    except ValueError:
        return settings.session_ttl_hours


def cookie_secure() -> bool:
    value = os.environ.get("STUDIO_COOKIE_SECURE")
    if value is None:
        return settings.session_cookie_secure
    return value.strip().lower() in {"1", "true", "yes"}


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """Return a portable ``scrypt$salt$digest`` string."""
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = encoded.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def verify_credentials(username: str, password: str) -> bool:
    expected_user = admin_username()
    if not hmac.compare_digest(username, expected_user):
        return False
    encoded = _configured_hash()
    if encoded:
        return verify_password(password, encoded)
    plaintext = _configured_plaintext()
    if not plaintext:
        return False
    return hmac.compare_digest(password, plaintext)


# ---------------------------------------------------------------------------
# Login throttling (per-process, per-client address)
# ---------------------------------------------------------------------------
_ATTEMPTS: dict[str, list[float]] = {}
_ATTEMPTS_LOCK = threading.Lock()


def _max_attempts() -> int:
    try:
        return max(1, int(os.environ.get("STUDIO_LOGIN_MAX_ATTEMPTS", settings.login_max_attempts)))
    except ValueError:
        return settings.login_max_attempts


def _window_seconds() -> int:
    try:
        return max(10, int(os.environ.get("STUDIO_LOGIN_WINDOW_SECONDS", settings.login_window_seconds)))
    except ValueError:
        return settings.login_window_seconds


def _client_key(request: Request) -> str:
    client = request.client
    return client.host if client is not None else "unknown"


def _recent(key: str, now_ts: float) -> list[float]:
    window = _window_seconds()
    events = [item for item in _ATTEMPTS.get(key, []) if item > now_ts - window]
    if events:
        _ATTEMPTS[key] = events
    else:
        _ATTEMPTS.pop(key, None)
    return events


def check_rate_limit(request: Request) -> None:
    key = _client_key(request)
    now_ts = time.monotonic()
    with _ATTEMPTS_LOCK:
        events = _recent(key, now_ts)
        if len(events) >= _max_attempts():
            retry_after = max(1, int(_window_seconds() - (now_ts - events[0])) + 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many sign-in attempts. Try again in {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )


def record_login_failure(request: Request) -> None:
    key = _client_key(request)
    now_ts = time.monotonic()
    with _ATTEMPTS_LOCK:
        events = _recent(key, now_ts)
        events.append(now_ts)
        _ATTEMPTS[key] = events


def clear_login_failures(request: Request) -> None:
    with _ATTEMPTS_LOCK:
        _ATTEMPTS.pop(_client_key(request), None)


def reset_rate_limits() -> None:
    with _ATTEMPTS_LOCK:
        _ATTEMPTS.clear()


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def create_session(username: str, request: Request) -> tuple[str, dict[str, Any]]:
    token = secrets.token_urlsafe(32)
    now = _utcnow()
    expires = now + timedelta(hours=session_ttl_hours())
    user_agent = request.headers.get("user-agent", "")
    store.create_auth_session(
        _token_digest(token),
        username,
        _iso(expires),
        ip=_client_key(request),
        user_agent=user_agent,
    )
    return token, {
        "username": username,
        "created_at": _iso(now),
        "expires_at": _iso(expires),
    }


def resolve_session(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    digest = _token_digest(token)
    row = store.get_auth_session(digest)
    if row is None:
        return None
    expires = _parse(str(row.get("expires_at", "")))
    now = _utcnow()
    if expires is None or expires <= now:
        store.delete_auth_session(digest)
        return None
    last_seen = _parse(str(row.get("last_seen_at", "")))
    if last_seen is None or (now - last_seen).total_seconds() > 60:
        store.touch_auth_session(digest)
    return {
        "username": row.get("username", ""),
        "created_at": row.get("created_at"),
        "expires_at": row.get("expires_at"),
        "last_seen_at": now.isoformat(timespec="seconds"),
    }


def revoke_session(token: str | None) -> None:
    if token:
        store.delete_auth_session(_token_digest(token))


def require_user(request: Request) -> dict[str, Any]:
    """FastAPI dependency: 401 unless a valid session cookie is present."""
    session = resolve_session(request.cookies.get(COOKIE_NAME))
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Session"},
        )
    request.state.user = session
    return session


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=session_ttl_hours() * 3600,
        httponly=True,
        samesite="lax",
        secure=cookie_secure(),
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=cookie_secure(),
    )
    response.headers["Cache-Control"] = "no-store"
