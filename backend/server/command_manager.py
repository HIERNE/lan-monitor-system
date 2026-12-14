"""Tạo command JSON và gửi tới đúng Agent đang Online.

Không đưa lệnh shell tùy ý vào payload. Lệnh nguồn chỉ được gọi từ API
remote-access đã xác thực phiên Admin đang hoạt động.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from backend.server.connection_manager import ClientUnavailable, ConnectionManager


PROCESS_CONTROL_COMMAND_TYPES = frozenset({
    "LIST_PROCESSES",
    "TERMINATE_PROCESS",
    "TERMINATE_PROCESS_GROUP",
})
ALLOWED_COMMAND_TYPES = frozenset({"PING_TEST", "SHUTDOWN", "RESTART"}) | PROCESS_CONTROL_COMMAND_TYPES


class CommandManager:
    def __init__(self, connections: ConnectionManager) -> None:
        self.connections = connections

    def send_command(
        self,
        *,
        client_id: str,
        command_id: str,
        command_type: str,
        parameter: dict | None = None,
    ) -> dict:
        if not isinstance(client_id, str) or not client_id.strip():
            return _result(client_id, command_id, command_type, "REJECTED", "client_id không hợp lệ")
        if not isinstance(command_id, str) or not command_id.strip() or len(command_id) > 64:
            return _result(client_id, command_id, command_type, "REJECTED", "command_id không hợp lệ")
        if command_type not in ALLOWED_COMMAND_TYPES:
            return _result(client_id, command_id, command_type, "REJECTED", "command_type không nằm trong allowlist")
        if parameter is None:
            parameter = {}
        if not isinstance(parameter, dict):
            return _result(client_id, command_id, command_type, "REJECTED", "parameter phải là object")
        invalid_parameter = validate_command_parameter(command_type, parameter)
        if invalid_parameter:
            return _result(client_id, command_id, command_type, "REJECTED", invalid_parameter)

        sent_at = _iso(datetime.now(timezone.utc))
        payload = {
            "type": "command",
            "data": {
                "command_id": command_id,
                "command_type": command_type,
                "parameter": parameter,
                "client_id": client_id,
                "sent_at": sent_at,
            },
        }
        raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            self.connections.send_bytes(client_id, raw)
        except ClientUnavailable:
            return _result(client_id, command_id, command_type, "FAILED", "client offline hoặc chưa kết nối")
        except OSError as exc:
            return _result(client_id, command_id, command_type, "FAILED", f"lỗi socket: {exc}")
        return _result(client_id, command_id, command_type, "SENT", "đã gửi", sent_at)


def validate_command_parameter(command_type: str, parameter: dict) -> str | None:
    if command_type == "LIST_PROCESSES":
        return "LIST_PROCESSES không nhận parameter" if parameter else None
    if command_type == "TERMINATE_PROCESS_GROUP":
        if set(parameter) != {"pids", "process_name"}:
            return "TERMINATE_PROCESS_GROUP cần đúng pids và process_name"
        pids = parameter["pids"]
        if (
            not isinstance(pids, list)
            or not pids
            or len(pids) > 64
            or any(isinstance(pid, bool) or not isinstance(pid, int) or pid < 5 for pid in pids)
            or len(set(pids)) != len(pids)
        ):
            return "pids phải là danh sách PID hợp lệ, duy nhất, tối đa 64 mục"
        name = parameter["process_name"]
        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 260
            or any(ord(char) < 32 for char in name)
        ):
            return "process_name không hợp lệ"
        return None
    if command_type != "TERMINATE_PROCESS":
        return None
    if set(parameter) != {"pid", "process_name"}:
        return "TERMINATE_PROCESS cần đúng pid và process_name"
    pid = parameter["pid"]
    name = parameter["process_name"]
    if isinstance(pid, bool) or not isinstance(pid, int) or pid < 5:
        return "pid phải là số nguyên hợp lệ"
    if (
        not isinstance(name, str)
        or not name.strip()
        or len(name) > 260
        or any(ord(char) < 32 for char in name)
    ):
        return "process_name không hợp lệ"
    return None


def _result(
    client_id: object,
    command_id: object,
    command_type: object,
    status: str,
    detail: str,
    sent_at: str | None = None,
) -> dict:
    return {
        "client_id": client_id,
        "command_id": command_id,
        "command_type": command_type,
        "status": status,
        "detail": detail,
        "sent_at": sent_at,
    }


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
