"""Authentication API for the operator console."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app import auth, store

router = APIRouter()


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


def _client_ip(request: Request) -> str:
    client = request.client
    return client.host if client is not None else "unknown"


@router.get("/auth/status")
def auth_status(response: Response) -> dict[str, Any]:
    """Public, non-secret description of the login configuration."""
    response.headers["Cache-Control"] = "no-store"
    return {
        "configured": auth.credentials_configured(),
        "username": auth.admin_username(),
        "session_hours": auth.session_ttl_hours(),
        "cookie_secure": auth.cookie_secure(),
    }


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    auth.check_rate_limit(request)
    username = payload.username.strip()
    if not auth.credentials_configured():
        store.add_audit(
            "auth.login",
            "failed",
            f"user={username[:64]} ip={_client_ip(request)} reason=not-configured",
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Sign-in is not configured. Set STUDIO_ADMIN_PASSWORD_HASH "
                "(or STUDIO_ADMIN_PASSWORD) in .env and restart the console."
            ),
        )

    if not auth.verify_credentials(username, payload.password):
        auth.record_login_failure(request)
        store.add_audit(
            "auth.login",
            "failed",
            f"user={username[:64]} ip={_client_ip(request)} reason=invalid-credentials",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Session"},
        )

    auth.clear_login_failures(request)
    store.purge_expired_auth_sessions()
    token, session = auth.create_session(username, request)
    auth.set_session_cookie(response, token)
    store.add_audit(
        "auth.login",
        "succeeded",
        f"user={username[:64]} ip={_client_ip(request)}",
    )
    return {
        "username": session["username"],
        "role": "Administrator",
        "session": {
            "created_at": session["created_at"],
            "expires_at": session["expires_at"],
        },
    }


@router.post("/auth/logout")
def logout(request: Request, response: Response) -> dict[str, bool]:
    session = auth.resolve_session(request.cookies.get(auth.COOKIE_NAME))
    auth.revoke_session(request.cookies.get(auth.COOKIE_NAME))
    auth.clear_session_cookie(response)
    if session is not None:
        store.add_audit(
            "auth.logout",
            "succeeded",
            f"user={str(session.get('username', ''))[:64]} ip={_client_ip(request)}",
        )
    return {"ok": True}


@router.get("/auth/me")
def me(
    response: Response,
    session: dict[str, Any] = Depends(auth.require_user),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "username": session["username"],
        "role": "Administrator",
        "session": {
            "created_at": session.get("created_at"),
            "expires_at": session.get("expires_at"),
            "last_seen_at": session.get("last_seen_at"),
        },
    }
