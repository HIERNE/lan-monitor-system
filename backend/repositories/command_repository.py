"""Bảng commands: lịch sử lệnh và kết quả (TV4)."""

from __future__ import annotations

import json

from backend.database.db_connection import query_all, query_one, transaction
from backend.repositories.utils import to_int, utcnow

PENDING = "PENDING"
MAX_LIMIT = 500


class CommandRepository:
    def expire_pending(self, timeout_seconds: int = 300) -> int:
        timeout_seconds = max(30, int(timeout_seconds))
        with transaction() as cur:
            cur.execute(
                "UPDATE commands SET status = %s, result_message = %s, completed_at = UTC_TIMESTAMP(3) "
                "WHERE status = %s AND created_at < UTC_TIMESTAMP(3) - INTERVAL %s SECOND",
                (
                    "FAILED",
                    f"Hết thời gian chờ phản hồi Agent sau {timeout_seconds} giây",
                    PENDING,
                    timeout_seconds,
                ),
            )
            return cur.rowcount

    def create(self, command_id: str, client_id: str, command_type: str,
               parameter: dict | None = None) -> None:
        with transaction() as cur:
            cur.execute(
                "INSERT INTO commands "
                "(command_id, client_id, command_type, parameter, status, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    command_id,
                    client_id,
                    command_type,
                    json.dumps(parameter or {}, ensure_ascii=False),
                    PENDING,
                    utcnow(),
                ),
            )

    def set_failed(self, command_id: str, status: str, message: str) -> bool:
        """Dùng khi không gửi được lệnh (client offline, bị từ chối)."""
        with transaction() as cur:
            cur.execute(
                "UPDATE commands SET status = %s, result_message = %s, completed_at = %s "
                "WHERE command_id = %s",
                (status, message[:65000], utcnow(), command_id),
            )
            return cur.rowcount > 0

    def apply_result(self, data: dict) -> bool:
        """Ghi command_result của Agent. False nếu command_id không tồn tại."""
        message = data.get("result_message")
        with transaction() as cur:
            cur.execute(
                "UPDATE commands SET status = %s, result_message = %s, exit_code = %s, "
                "completed_at = %s WHERE command_id = %s AND client_id = %s",
                (
                    data["status"],
                    message if isinstance(message, str) else None,
                    to_int(data.get("exit_code")),
                    utcnow(),
                    data["command_id"],
                    data["client_id"],
                ),
            )
            return cur.rowcount > 0

    def get(self, command_id: str) -> dict | None:
        return query_one("SELECT * FROM commands WHERE command_id = %s", (command_id,))

    def list_recent(self, client_id: str | None = None, limit: int = 100) -> list[dict]:
        limit = max(1, min(int(limit), MAX_LIMIT))
        if client_id:
            return query_all(
                "SELECT * FROM commands WHERE client_id = %s "
                "ORDER BY created_at DESC LIMIT %s",
                (client_id, limit),
            )
        return query_all("SELECT * FROM commands ORDER BY created_at DESC LIMIT %s", (limit,))
