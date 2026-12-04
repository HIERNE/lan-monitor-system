"""Dữ liệu máy trả cho React (TV4). Thời gian là chuỗi ISO-8601 UTC có 'Z'."""

from __future__ import annotations

from pydantic import BaseModel

from backend.repositories.utils import to_iso


class ClientOut(BaseModel):
    client_id: str
    hostname: str
    ip_address: str | None = None
    mac_address: str | None = None
    network_name: str | None = None
    os_name: str | None = None
    cpu_name: str | None = None
    cpu_cores: int | None = None
    cpu_threads: int | None = None
    ram_total: int | None = None
    disk_total: int | None = None
    boot_time: str | None = None
    status: str
    first_seen: str | None = None
    last_seen: str | None = None
    updated_at: str | None = None

    @classmethod
    def from_row(cls, row: dict) -> "ClientOut":
        values = dict(row)
        for key in ("boot_time", "first_seen", "last_seen", "updated_at"):
            values[key] = to_iso(values.get(key))
        return cls(**values)


class SummaryOut(BaseModel):
    total: int
    online: int
    offline: int
