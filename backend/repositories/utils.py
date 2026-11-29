"""Hàm tiện ích chung cho repository (TV4): chuẩn hóa thời gian và số."""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Giờ UTC hiện tại dạng naive, đúng kiểu DATETIME(3) của MySQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_ts(value: object) -> datetime | None:
    """ISO-8601 ('...Z' hoặc '+00:00') -> datetime UTC naive. Sai định dạng -> None."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def to_iso(value: datetime | None) -> str | None:
    """datetime UTC naive -> chuỗi ISO-8601 có 'Z' để trả cho API/React."""
    if value is None:
        return None
    return value.isoformat(timespec="milliseconds") + "Z"


def to_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def to_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def to_text(value: object, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text[:max_length] if text else None