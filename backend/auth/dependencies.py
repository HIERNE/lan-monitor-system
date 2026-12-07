"""FastAPI dependencies for session authentication, CSRF, and role checks."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

from fastapi import HTTPException, Request

from backend.auth import repository
from backend.auth.security import token_digest, tokens_match

SESSION_COOKIE_NAME = "lan_monitor_session"


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: int
    username: str
    role: str


def session_lifetime_hours() -> int:
    value = int(os.environ.get("AUTH_SESSION_TTL_HOURS", "8"))
    if not 1 <= value <= 168:
        raise ValueError("AUTH_SESSION_TTL_HOURS phải nằm trong khoảng 1–168")
    return value


def session_cookie_secure() -> bool:
    return os.environ.get("AUTH_COOKIE_SECURE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def get_session_user(request: Request) -> AuthenticatedUser:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập")

    session = repository.get_active_session(token_digest(token))
    if session is None:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập hết hạn hoặc không hợp lệ")

    request.state.session_hash = token_digest(token)
    request.state.csrf_token = session["csrf_token"]
    return AuthenticatedUser(
        user_id=int(session["user_id"]),
        username=session["username"],
        role=session["role"],
    )


def require_roles(*roles: str, csrf: bool = False) -> Callable:
    allowed = frozenset(roles)

    def dependency(request: Request) -> AuthenticatedUser:
        user = get_session_user(request)
        if user.role not in allowed:
            raise HTTPException(status_code=403, detail="Bạn không có quyền thực hiện thao tác này")
        if csrf:
            submitted = request.headers.get("X-CSRF-Token", "")
            expected = request.state.csrf_token
            if not submitted or not tokens_match(submitted, expected):
                raise HTTPException(status_code=403, detail="CSRF token không hợp lệ")
        return user

    return dependency
