"""MOD-2.3.2 đến MOD-2.3.5: buffer, tách newline, parse và validate JSON.

Agent gửi UTF-8, mỗi thông điệp một dòng (DF-02):

    {"type": "monitor"|"heartbeat"|"command_result", "data": {...}}\\n

Một lần recv có thể chỉ là một phần dòng, hoặc chứa nhiều dòng.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
from dataclasses import dataclass
from datetime import datetime

from backend.models.message import MAX_REMOTE_FRAME_BASE64_BYTES


INBOUND_TYPES = frozenset({"monitor", "heartbeat", "command_result", "remote_access"})
COMMAND_RESULT_STATUS = frozenset({"SUCCESS", "FAILED"})
REMOTE_ACCESS_KINDS = frozenset({
    "response",
    "screen_frame",
    "screen_error",
    "download_begin",
    "download_chunk",
    "download_end",
    "session_closed",
})
MONITOR_FIELDS = {
    "ip_address": ("str", False),
    "mac_address": ("str", False),
    "network_name": ("str", True),
    "os_name": ("str", False),
    "cpu_name": ("str", True),
    "cpu_cores": ("uint", True),
    "cpu_threads": ("uint", True),
    "cpu_usage": ("percent", False),
    "ram_total": ("uint", False),
    "ram_used": ("uint", False),
    "ram_free": ("uint", False),
    "ram_usage": ("percent", False),
    "disk_total": ("uint", False),
    "disk_used": ("uint", False),
    "disk_free": ("uint", False),
    "disk_usage": ("percent", False),
    "boot_time": ("iso", False),
    "uptime_seconds": ("uint", False),
    "collected_at": ("iso", False),
}


@dataclass(frozen=True)
class ParsedMessage:
    message_type: str
    data: dict


@dataclass(frozen=True)
class ParseError:
    code: str
    detail: str


class MessageTooLarge(Exception):
    """Buffer hoặc một dòng vượt MAX_MESSAGE_BYTES."""


class FrameBuffer:
    """Buffer riêng của một socket. Giữ phần chưa có newline."""

    def __init__(self, max_message_bytes: int) -> None:
        if max_message_bytes <= 0:
            raise ValueError("max_message_bytes phải lớn hơn 0")
        self.max_message_bytes = max_message_bytes
        self._buffer = bytearray()

    def feed(self, chunk: bytes) -> list[bytes]:
        if not chunk:
            return []
        self._buffer.extend(chunk)
        frames: list[bytes] = []
        while True:
            newline_at = self._buffer.find(b"\n")
            if newline_at == -1:
                if len(self._buffer) > self.max_message_bytes:
                    self._buffer.clear()
                    raise MessageTooLarge("buffer vượt giới hạn trước khi có newline")
                break
            raw_line = bytes(self._buffer[:newline_at])
            del self._buffer[: newline_at + 1]
            if raw_line.endswith(b"\r"):
                raw_line = raw_line[:-1]
            if len(raw_line) > self.max_message_bytes:
                raise MessageTooLarge("một message vượt giới hạn")
            if raw_line.strip() == b"":
                continue
            frames.append(raw_line)
        return frames

    def pending_size(self) -> int:
        return len(self._buffer)


def parse_message(frame: bytes, *, agent_token: str = "") -> ParsedMessage | ParseError:
    """Giải mã một dòng đã đủ newline. Không thực thi nội dung JSON."""
    try:
        text = frame.decode("utf-8")
    except UnicodeDecodeError:
        return ParseError("invalid_utf8", "message không phải UTF-8")

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return ParseError("invalid_json", "JSON không hợp lệ")

    if not isinstance(payload, dict):
        return ParseError("invalid_schema", "root phải là object")

    message_type = payload.get("type")
    data = payload.get("data")
    if not isinstance(message_type, str) or message_type not in INBOUND_TYPES:
        return ParseError("unsupported_type", "type không thuộc monitor, heartbeat, command_result")
    if not isinstance(data, dict):
        return ParseError("invalid_schema", "data phải là object")

    if agent_token:
        supplied = data.get("token")
        if not isinstance(supplied, str) or not _token_matches(supplied, agent_token):
            return ParseError("unauthorized", "token Agent không hợp lệ")

    normalized = {key: value for key, value in data.items() if key != "token"}
    error = _validate_data(message_type, normalized)
    if error is not None:
        return error
    return ParsedMessage(message_type=message_type, data=normalized)


def _validate_data(message_type: str, data: dict) -> ParseError | None:
    client_id = _clean_text(data.get("client_id"), 100)
    if client_id is None:
        return ParseError("missing_field", "data.client_id là bắt buộc")
    data["client_id"] = client_id

    if message_type == "monitor":
        hostname = _clean_text(data.get("hostname"), 255)
        if hostname is None:
            return ParseError("missing_field", "monitor cần data.hostname")
        data["hostname"] = hostname
        return _validate_monitor_numbers(data)

    if message_type == "heartbeat" and "sent_at" in data:
        if not _is_iso(data["sent_at"]):
            return ParseError("invalid_field", "sent_at phải là thời gian ISO-8601")

    if message_type == "command_result":
        command_id = _clean_text(data.get("command_id"), 64)
        status = data.get("status")
        if command_id is None:
            return ParseError("missing_field", "command_result cần data.command_id")
        if not isinstance(status, str) or status not in COMMAND_RESULT_STATUS:
            return ParseError("invalid_field", "status không thuộc SUCCESS, FAILED")
        data["command_id"] = command_id
        if "exit_code" in data and data["exit_code"] is not None and not _is_int(data["exit_code"]):
            return ParseError("invalid_field", "exit_code phải là số nguyên")
        if "result_message" in data:
            if not isinstance(data["result_message"], str):
                return ParseError("invalid_field", "result_message phải là chuỗi")
        if "finished_at" in data and not _is_iso(data["finished_at"]):
            return ParseError("invalid_field", "finished_at phải là thời gian ISO-8601")
    if message_type == "remote_access":
        session_id = _clean_text(data.get("session_id"), 64)
        kind = data.get("kind")
        if session_id is None or not isinstance(kind, str) or kind not in REMOTE_ACCESS_KINDS:
            return ParseError("invalid_field", "remote_access cần session_id và kind hợp lệ")
        data["session_id"] = session_id
        request_id = _clean_text(data.get("request_id"), 64)
        if kind in {"response", "download_begin", "download_chunk", "download_end"} and request_id is None:
            return ParseError("invalid_field", "remote_access cần request_id")
        if request_id is not None:
            data["request_id"] = request_id
        if kind == "response":
            if not isinstance(data.get("ok"), bool):
                return ParseError("invalid_field", "response cần trường ok dạng boolean")
            if data["ok"] and not isinstance(data.get("payload", {}), dict):
                return ParseError("invalid_field", "response payload phải là object")
            if not data["ok"] and not isinstance(data.get("error", ""), str):
                return ParseError("invalid_field", "response error phải là chuỗi")
        if "frame" in data and (
            not isinstance(data["frame"], str)
            or len(data["frame"]) > MAX_REMOTE_FRAME_BASE64_BYTES
        ):
            return ParseError("invalid_field", "frame vượt giới hạn")
        if kind == "screen_frame" and not isinstance(data.get("frame"), str):
            return ParseError("invalid_field", "screen_frame cần frame")
        if "content" in data and (
            not isinstance(data["content"], str) or len(data["content"]) > 42_000
        ):
            return ParseError("invalid_field", "content vượt giới hạn")
        if kind == "download_begin":
            if (
                not isinstance(data.get("size"), int)
                or isinstance(data.get("size"), bool)
                or not 0 <= data["size"] <= 5 * 1024 * 1024
                or not isinstance(data.get("chunk_count"), int)
                or isinstance(data.get("chunk_count"), bool)
                or not 1 <= data["chunk_count"] <= 200
                or not isinstance(data.get("filename"), str)
                or not data["filename"]
                or len(data["filename"]) > 255
            ):
                return ParseError("invalid_field", "download_begin thiếu metadata hợp lệ")
        if kind == "download_chunk":
            if (
                not isinstance(data.get("chunk_index"), int)
                or isinstance(data.get("chunk_index"), bool)
                or data["chunk_index"] < 0
                or not isinstance(data.get("content"), str)
            ):
                return ParseError("invalid_field", "download_chunk cần chunk_index")
            try:
                decoded = base64.b64decode(data.get("content", ""), validate=True)
            except (binascii.Error, ValueError):
                return ParseError("invalid_field", "download_chunk content không phải base64 hợp lệ")
            if len(decoded) > 30 * 1024:
                return ParseError("invalid_field", "download_chunk vượt giới hạn")
        if kind == "screen_error" and not isinstance(data.get("detail", ""), str):
            return ParseError("invalid_field", "screen_error detail phải là chuỗi")
        if kind == "session_closed" and not isinstance(data.get("reason", ""), str):
            return ParseError("invalid_field", "session_closed reason phải là chuỗi")
    return None


def _validate_monitor_numbers(data: dict) -> ParseError | None:
    for field, (kind, nullable) in MONITOR_FIELDS.items():
        if field not in data:
            continue
        value = data[field]
        if value is None:
            if nullable:
                continue
            return ParseError("invalid_field", f"{field} không được null")
        if kind == "str" and not isinstance(value, str):
            return ParseError("invalid_field", f"{field} phải là chuỗi")
        if kind == "uint" and (not _is_int(value) or value < 0):
            return ParseError("invalid_field", f"{field} phải là số nguyên không âm")
        if kind == "percent" and (
            not _is_number(value)
            or not math.isfinite(float(value))
            or not 0 <= float(value) <= 100
        ):
            return ParseError("invalid_field", f"{field} phải nằm trong khoảng 0–100")
        if kind == "iso" and not _is_iso(value):
            return ParseError("invalid_field", f"{field} phải là thời gian ISO-8601")

    for used_field, total_field in (("ram_used", "ram_total"), ("disk_used", "disk_total")):
        if used_field in data and total_field in data and data[used_field] > data[total_field]:
            return ParseError("invalid_field", f"{used_field} không được lớn hơn {total_field}")
    return None


def _is_iso(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _clean_text(value: object, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > max_length:
        return None
    if any(ord(char) < 32 for char in text):
        return None
    return text


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _token_matches(supplied: str, expected: str) -> bool:
    import hmac

    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))
