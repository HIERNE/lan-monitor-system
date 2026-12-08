"""REST: gửi lệnh Agent thông thường và xem lịch sử.

Lệnh nguồn chỉ được gửi qua các endpoint Admin-only trong remote-access.
"""

from __future__ import annotations

import hmac
import os
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from backend.auth.dependencies import AuthenticatedUser, require_roles
from backend.api.schemas.command_schema import CommandCreate, CommandOut
from backend.repositories.client_repository import ClientRepository
from backend.repositories.command_repository import MAX_LIMIT, CommandRepository
from backend.server.command_manager import (
    ALLOWED_COMMAND_TYPES,
    PROCESS_CONTROL_COMMAND_TYPES,
    validate_command_parameter,
)

router = APIRouter(prefix="/api", tags=["commands"])
_clients = ClientRepository()
_commands = CommandRepository()
_REMOTE_POWER_COMMANDS = frozenset({"SHUTDOWN", "RESTART"})


@router.post("/clients/{client_id}/commands", response_model=CommandOut, status_code=202)
def send_command(
    client_id: str,
    body: CommandCreate,
    request: Request,
    process_control_token: str | None = Header(default=None, alias="X-Process-Control-Token"),
    user: AuthenticatedUser = Depends(require_roles("operator", "admin", csrf=True)),
):
    if body.command_type in PROCESS_CONTROL_COMMAND_TYPES and user.role != "admin":
        raise HTTPException(403, "Chỉ Admin mới được quản lý tiến trình")
    if body.command_type in _REMOTE_POWER_COMMANDS:
        raise HTTPException(
            422,
            "SHUTDOWN/RESTART chỉ được gửi qua API remote-access dành cho Admin",
        )
    if body.command_type not in ALLOWED_COMMAND_TYPES:
        raise HTTPException(422, f"command_type phải thuộc {sorted(ALLOWED_COMMAND_TYPES)}")
    if body.command_type in PROCESS_CONTROL_COMMAND_TYPES:
        _require_process_control_token(process_control_token)
        invalid_parameter = validate_command_parameter(body.command_type, body.parameter)
        if invalid_parameter:
            raise HTTPException(422, invalid_parameter)
    if not _clients.exists(client_id):
        raise HTTPException(404, "Không tìm thấy máy")

    command_id = f"cmd-{uuid.uuid4().hex[:16]}"
    _commands.create(command_id, client_id, body.command_type, body.parameter)

    runtime = request.app.state.runtime
    result = runtime.commands.send_command(
        client_id=client_id,
        command_id=command_id,
        command_type=body.command_type,
        parameter=body.parameter,
    )
    if result["status"] != "SENT":
        _commands.set_failed(command_id, result["status"], result["detail"])
        raise HTTPException(409, result["detail"])
    return CommandOut.from_row(_commands.get(command_id))  # PENDING đến khi có command_result


def _require_process_control_token(supplied: str | None) -> None:
    expected = os.environ.get("PROCESS_CONTROL_TOKEN", "")
    if len(expected) < 32:
        raise HTTPException(503, "Process control chưa được bật trên máy chủ")
    if not hmac.compare_digest(supplied or "", expected):
        raise HTTPException(403, "Process control token không hợp lệ")


@router.get("/commands", response_model=list[CommandOut])
def list_commands(
    client_id: str | None = None,
    limit: int = Query(100, ge=1, le=MAX_LIMIT),
    _: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin")),
):
    return [CommandOut.from_row(row) for row in _commands.list_recent(client_id, limit)]


@router.get("/commands/{command_id}", response_model=CommandOut)
def get_command(
    command_id: str,
    _: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin")),
):
    row = _commands.get(command_id)
    if row is None:
        raise HTTPException(404, "Không tìm thấy lệnh")
    return CommandOut.from_row(row)
