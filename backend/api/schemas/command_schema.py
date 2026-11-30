"""Lệnh điều khiển (TV4). Bản giữa kỳ chỉ cho phép PING_TEST."""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

from backend.repositories.utils import to_iso


class CommandCreate(BaseModel):
    command_type: str = Field(default="PING_TEST", max_length=50)
    parameter: dict = Field(default_factory=dict)


class CommandOut(BaseModel):
    command_id: str
    client_id: str
    command_type: str
    parameter: dict = Field(default_factory=dict)
    status: str
    result_message: str | None = None
    exit_code: int | None = None
    created_at: str
    completed_at: str | None = None

    @classmethod
    def from_row(cls, row: dict) -> "CommandOut":
        values = dict(row)
        try:
            values["parameter"] = json.loads(values.get("parameter") or "{}")
        except (TypeError, ValueError):
            values["parameter"] = {}
        values["created_at"] = to_iso(values["created_at"])
        values["completed_at"] = to_iso(values.get("completed_at"))
        return cls(**values)
