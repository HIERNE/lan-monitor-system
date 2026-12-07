"""REST: gửi lệnh Agent thông thường và xem lịch sử.

Lệnh nguồn chỉ được gửi qua các endpoint Admin-only trong remote-access.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from backend.auth.dependencies import AuthenticatedUser, require_roles
from backend.api.schemas.command_schema import CommandCreate, CommandOut
from backend.repositories.client_repository import ClientRepository
from backend.repositories.command_repository import MAX_LIMIT, CommandRepository
from backend.server.command_manager import ALLOWED_COMMAND_TYPES

router = APIRouter(prefix="/api", tags=["commands"])
_clients = ClientRepository()
_commands = CommandRepository()
_REMOTE_POWER_COMMANDS = frozenset({"SHUTDOWN", "RESTART"})


@router.post("/clients/{client_id}/commands", response_model=CommandOut, status_code=202)
def send_command(
    client_id: str,
    body: CommandCreate,
    request: Request,
    _: AuthenticatedUser = Depends(require_roles("operator", "admin", csrf=True)),
):
    if body.command_type in _REMOTE_POWER_COMMANDS:
        raise HTTPException(
            422,
            "SHUTDOWN/RESTART chỉ được gửi qua API remote-access dành cho Admin",
        )
    if body.command_type not in ALLOWED_COMMAND_TYPES:
        raise HTTPException(422, f"command_type phải thuộc {sorted(ALLOWED_COMMAND_TYPES)}")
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
