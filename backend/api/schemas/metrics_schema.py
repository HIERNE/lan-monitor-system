"""Một mẫu CPU/RAM/ổ đĩa trả cho React (TV4). Dung lượng tính bằng byte."""

from __future__ import annotations

from pydantic import BaseModel

from backend.repositories.utils import to_iso


class MetricOut(BaseModel):
    metric_id: int
    client_id: str
    cpu_usage: float | None = None
    ram_used: int | None = None
    ram_free: int | None = None
    ram_usage: float | None = None
    disk_used: int | None = None
    disk_free: int | None = None
    disk_usage: float | None = None
    uptime_seconds: int | None = None
    collected_at: str
    received_at: str

    @classmethod
    def from_row(cls, row: dict) -> "MetricOut":
        values = dict(row)
        values["collected_at"] = to_iso(values["collected_at"])
        values["received_at"] = to_iso(values["received_at"])
        return cls(**values)
