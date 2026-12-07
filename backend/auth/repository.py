"""MySQL persistence for users and revocable browser sessions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from backend.database.db_connection import query_one, transaction

ROLES = ("viewer", "operator", "admin")


def get_user_by_username(username: str) -> dict[str, Any] | None:
    return query_one(
        """
        SELECT user_id, username, password_hash, role, is_active, created_at
        FROM auth_users WHERE username = %s
        """,
        (username,),
    )


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    return query_one(
        """
        SELECT user_id, username, role, is_active, created_at
        FROM auth_users WHERE user_id = %s
        """,
        (user_id,),
    )


def list_users() -> list[dict[str, Any]]:
    with transaction(dictionary=True) as cur:
        cur.execute(
            """
            SELECT user_id, username, role, is_active, created_at
            FROM auth_users ORDER BY username
            """
        )
        return cur.fetchall()


def create_user(username: str, password_hash: str, role: str) -> int:
    if role not in ROLES:
        raise ValueError("Vai trò không hợp lệ")
    with transaction() as cur:
        cur.execute(
            """
            INSERT INTO auth_users (username, password_hash, role, is_active, created_at)
            VALUES (%s, %s, %s, 1, UTC_TIMESTAMP(3))
            """,
            (username, password_hash, role),
        )
        return int(cur.lastrowid)


def set_user_role(username: str, role: str) -> bool:
    return set_user_access(username, role, None)


def set_user_access(username: str, role: str | None, is_active: bool | None) -> bool:
    if role is not None and role not in ROLES:
        raise ValueError("Vai trò không hợp lệ")
    assignments = []
    values: list[Any] = []
    if role is not None:
        assignments.append("role = %s")
        values.append(role)
    if is_active is not None:
        assignments.append("is_active = %s")
        values.append(int(is_active))
    if not assignments:
        return False
    with transaction(dictionary=True) as cur:
        cur.execute(
            "SELECT role, is_active FROM auth_users WHERE username = %s FOR UPDATE",
            (username,),
        )
        current = cur.fetchone()
        if current is None:
            return False
        will_remain_admin = (
            (role is None or role == "admin")
            and (is_active is None or bool(is_active))
        )
        if current["role"] == "admin" and bool(current["is_active"]) and not will_remain_admin:
            cur.execute(
                "SELECT user_id FROM auth_users WHERE role = 'admin' AND is_active = 1 FOR UPDATE"
            )
            if len(cur.fetchall()) <= 1:
                raise ValueError("Không thể hạ quyền hoặc vô hiệu hóa admin cuối cùng")
        values = []
        if role is not None:
            values.append(role)
        if is_active is not None:
            values.append(int(is_active))
        values.append(username)
        cur.execute(
            f"UPDATE auth_users SET {', '.join(assignments)} WHERE username = %s",
            tuple(values),
        )
        return True


def set_password(username: str, password_hash: str) -> bool:
    with transaction() as cur:
        cur.execute(
            "UPDATE auth_users SET password_hash = %s WHERE username = %s",
            (password_hash, username),
        )
        return cur.rowcount > 0


def revoke_user_sessions(user_id: int, except_session_hash: str | None = None) -> None:
    sql = "UPDATE auth_sessions SET revoked_at = UTC_TIMESTAMP(3) WHERE user_id = %s AND revoked_at IS NULL"
    values: tuple[Any, ...] = (user_id,)
    if except_session_hash:
        sql += " AND session_hash <> %s"
        values += (except_session_hash,)
    with transaction() as cur:
        cur.execute(sql, values)


def create_session(
    user_id: int,
    session_hash: str,
    csrf_token: str,
    lifetime_hours: int,
) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    expires_at = now + timedelta(hours=lifetime_hours)
    with transaction() as cur:
        cur.execute(
            "DELETE FROM auth_sessions WHERE expires_at <= UTC_TIMESTAMP(3) OR revoked_at IS NOT NULL"
        )
        cur.execute(
            """
            INSERT INTO auth_sessions
                (session_hash, user_id, csrf_token, created_at, expires_at, revoked_at)
            VALUES (%s, %s, %s, %s, %s, NULL)
            """,
            (session_hash, user_id, csrf_token, now, expires_at),
        )


def get_active_session(session_hash: str) -> dict[str, Any] | None:
    return query_one(
        """
        SELECT s.user_id, s.csrf_token, u.username, u.role
        FROM auth_sessions AS s
        INNER JOIN auth_users AS u ON u.user_id = s.user_id
        WHERE s.session_hash = %s
          AND s.revoked_at IS NULL
          AND s.expires_at > UTC_TIMESTAMP(3)
          AND u.is_active = 1
        """,
        (session_hash,),
    )


def revoke_session(session_hash: str) -> None:
    with transaction() as cur:
        cur.execute(
            """
            UPDATE auth_sessions SET revoked_at = UTC_TIMESTAMP(3)
            WHERE session_hash = %s AND revoked_at IS NULL
            """,
            (session_hash,),
        )
