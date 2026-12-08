"""Browser login, session management, and admin user management."""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Literal

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend.auth import repository
from backend.auth.dependencies import (
    SESSION_COOKIE_NAME,
    AuthenticatedUser,
    require_roles,
    session_cookie_secure,
    session_lifetime_hours,
)
from backend.auth.security import (
    burn_password_check,
    hash_password,
    new_session_token,
    token_digest,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["authentication"])
USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{3,64}$")
ROLE = Literal["viewer", "operator", "admin"]
LOGIN_LIMIT = 8
LOGIN_WINDOW_SECONDS = 900
_login_failures: dict[str, deque[float]] = defaultdict(deque)
_login_failures_lock = threading.Lock()


class LoginBody(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserCreateBody(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=12, max_length=256)
    role: ROLE


class UserUpdateBody(BaseModel):
    role: ROLE | None = None
    is_active: bool | None = None


class PasswordChangeBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


def _validate_username(username: str) -> str:
    normalized = username.strip().lower()
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise HTTPException(
            status_code=422,
            detail="Tên đăng nhập chỉ gồm 3–64 ký tự chữ thường, số, dấu chấm, gạch dưới hoặc gạch ngang",
        )
    return normalized


def _public_user(user: dict) -> dict:
    return {
        "user_id": int(user["user_id"]),
        "username": user["username"],
        "role": user["role"],
        "is_active": bool(user["is_active"]),
    }


def _set_session_cookie(response: Response, token: str, lifetime_hours: int) -> None:
    secure = session_cookie_secure()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=lifetime_hours * 3600,
        httponly=True,
        secure=secure,
        samesite="none" if secure else "lax",
        path="/",
    )


def _login_is_limited(client_ip: str) -> bool:
    now = time.monotonic()
    with _login_failures_lock:
        if len(_login_failures) >= 4096 and client_ip not in _login_failures:
            _login_failures.pop(next(iter(_login_failures)))
        for address, failures in list(_login_failures.items()):
            while failures and now - failures[0] >= LOGIN_WINDOW_SECONDS:
                failures.popleft()
            if not failures:
                _login_failures.pop(address, None)
        return len(_login_failures[client_ip]) >= LOGIN_LIMIT


def _record_login_failure(client_ip: str) -> None:
    with _login_failures_lock:
        _login_failures[client_ip].append(time.monotonic())


@router.post("/login")
def login(body: LoginBody, response: Response, request: Request):
    client_ip = request.client.host if request.client else "unknown"
    if _login_is_limited(client_ip):
        raise HTTPException(status_code=429, detail="Quá nhiều lần đăng nhập thất bại; thử lại sau 15 phút")

    username = body.username.strip().lower()
    user = repository.get_user_by_username(username)
    if user is None:
        burn_password_check(body.password)
        _record_login_failure(client_ip)
        raise HTTPException(status_code=401, detail="Tên đăng nhập hoặc mật khẩu không đúng")
    password_valid = verify_password(body.password, user["password_hash"])
    if not bool(user["is_active"]) or not password_valid:
        _record_login_failure(client_ip)
        raise HTTPException(status_code=401, detail="Tên đăng nhập hoặc mật khẩu không đúng")

    with _login_failures_lock:
        _login_failures.pop(client_ip, None)
    lifetime_hours = session_lifetime_hours()
    session_token = new_session_token()
    csrf_token = secrets.token_urlsafe(32)
    repository.create_session(
        int(user["user_id"]),
        token_digest(session_token),
        csrf_token,
        lifetime_hours,
    )
    _set_session_cookie(response, session_token, lifetime_hours)
    return {"user": _public_user(user), "csrf_token": csrf_token}


@router.get("/me")
def current_user(
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin")),
):
    return {
        "user": {
            "user_id": user.user_id,
            "username": user.username,
            "role": user.role,
        },
        "csrf_token": request.state.csrf_token,
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    user: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin", csrf=True)),
):
    remote_access = getattr(request.app.state, "remote_access", None)
    if remote_access is not None:
        remote_access.stop_user(user.user_id)
    repository.revoke_session(request.state.session_hash)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=session_cookie_secure(),
        samesite="lax",
    )
    return {"ok": True}


@router.post("/change-password")
def change_password(
    body: PasswordChangeBody,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin", csrf=True)),
):
    record = repository.get_user_by_username(user.username)
    if record is None or not verify_password(body.current_password, record["password_hash"]):
        raise HTTPException(status_code=400, detail="Mật khẩu hiện tại không đúng")
    try:
        password_hash = hash_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    repository.set_password(user.username, password_hash)
    repository.revoke_user_sessions(user.user_id, request.state.session_hash)
    return {"ok": True}


@router.get("/users")
def list_users(
    _: AuthenticatedUser = Depends(require_roles("admin")),
):
    return [_public_user(user) | {"created_at": user["created_at"]} for user in repository.list_users()]


@router.post("/users", status_code=201)
def create_user(
    body: UserCreateBody,
    _: AuthenticatedUser = Depends(require_roles("admin", csrf=True)),
):
    username = _validate_username(body.username)
    try:
        password_hash = hash_password(body.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        user_id = repository.create_user(username, password_hash, body.role)
    except mysql.connector.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại") from exc
    user = repository.get_user_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=500, detail="Không thể đọc lại tài khoản vừa tạo")
    return _public_user(user)


@router.patch("/users/{username}")
def update_user(
    username: str,
    body: UserUpdateBody,
    current_user: AuthenticatedUser = Depends(require_roles("admin", csrf=True)),
):
    if body.role is None and body.is_active is None:
        raise HTTPException(status_code=422, detail="Cần cung cấp role hoặc is_active")
    normalized = _validate_username(username)
    if normalized == current_user.username and body.is_active is False:
        raise HTTPException(status_code=409, detail="Không thể vô hiệu hóa tài khoản đang đăng nhập")
    if normalized == current_user.username and body.role not in (None, "admin"):
        raise HTTPException(status_code=409, detail="Không thể tự hạ quyền admin")
    try:
        updated = repository.set_user_access(normalized, body.role, body.is_active)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")
    user = repository.get_user_by_username(normalized)
    if user is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")
    return _public_user(user)
