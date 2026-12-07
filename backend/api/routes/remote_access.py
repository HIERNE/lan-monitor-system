"""Admin-only, audited remote screen and allowlisted file access."""

from __future__ import annotations

import ipaddress
import os
import uuid
from typing import Callable, Literal
from urllib.parse import urlsplit
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.api.schemas.command_schema import CommandOut
from backend.auth.dependencies import AuthenticatedUser, require_roles, session_cookie_secure
from backend.database.db_connection import query_all
from backend.repositories.client_repository import ClientRepository
from backend.repositories.command_repository import CommandRepository
from backend.server.command_manager import ALLOWED_COMMAND_TYPES
from backend.services.remote_access import RemoteAccessError, get_remote_session_record

router = APIRouter(prefix="/api/remote", tags=["remote access"])
_commands = CommandRepository()
_clients = ClientRepository()


class StartSessionBody(BaseModel):
    client_id: str = Field(min_length=1, max_length=100)


class FileOperationBody(BaseModel):
    root_index: int = Field(ge=0)
    path: str = Field(max_length=1024)


class PowerActionBody(BaseModel):
    action: Literal["shutdown", "restart"]


def _manager(request: Request):
    manager = request.app.state.remote_access
    runtime = request.app.state.runtime
    if not runtime.config.agent_token or not runtime.config.tls_certfile or not runtime.config.tls_keyfile:
        raise HTTPException(
            status_code=503,
            detail="Remote access cần bật AGENT_TOKEN và TLS TCP trên Server",
        )
    if request.url.scheme != "https":
        origin_header = request.headers.get("origin")
        try:
            peer_is_loopback = bool(
                request.client and ipaddress.ip_address(request.client.host).is_loopback
            )
        except ValueError:
            peer_is_loopback = False
        if origin_header is None and request.method in {"GET", "HEAD"}:
            origin_is_loopback = True
        else:
            origin = urlsplit(origin_header or "")
            origin_is_loopback = (
                origin.scheme == "http"
                and origin.hostname in {"localhost", "127.0.0.1", "::1"}
            )
        if not (peer_is_loopback and origin_is_loopback):
            raise HTTPException(
                status_code=503,
                detail="Remote access qua mạng cần HTTPS và AUTH_COOKIE_SECURE=true",
            )
    if request.url.scheme == "https" and not session_cookie_secure():
        raise HTTPException(status_code=503, detail="HTTPS remote access cần AUTH_COOKIE_SECURE=true")
    return manager


def _session(manager, session_id: str, user_id: int):
    try:
        return manager.get_owned_session(session_id, user_id)
    except RemoteAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sessions", status_code=201)
def start_session(
    body: StartSessionBody,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("admin", csrf=True)),
):
    manager = _manager(request)
    try:
        return manager.start_session(user_id=user.user_id, client_id=body.client_id)
    except RemoteAccessError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/stop")
def stop_session(
    session_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("admin", csrf=True)),
):
    manager = _manager(request)
    try:
        session = manager.get_owned_session(session_id, user.user_id)
    except RemoteAccessError:
        session = None
    if session is None:
        record = get_remote_session_record(session_id, user.user_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên")
        return {"session_id": session_id, "status": record["status"]}
    manager.end_session(session_id, user_id=user.user_id, reason="admin_closed")
    return {"session_id": session_id, "status": "closed"}


@router.post(
    "/sessions/{session_id}/power-action",
    status_code=202,
    response_model=CommandOut,
)
def schedule_power_action(
    session_id: str,
    body: PowerActionBody,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("admin", csrf=True)),
):
    manager = _manager(request)
    session = _session(manager, session_id, user.user_id)
    return _schedule_power_command(
        request,
        session.client_id,
        body,
        lambda outcome: manager.audit_action(
            session,
            f"{body.action}_requested",
            outcome,
        ),
    )


@router.post(
    "/clients/{client_id}/power-action",
    status_code=202,
    response_model=CommandOut,
)
def schedule_client_power_action(
    client_id: str,
    body: PowerActionBody,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("admin", csrf=True)),
):
    manager = _manager(request)
    if not _clients.exists(client_id):
        raise HTTPException(404, "Không tìm thấy máy")
    return _schedule_power_command(
        request,
        client_id,
        body,
        lambda outcome: manager.audit_client_action(
            actor_user_id=user.user_id,
            client_id=client_id,
            action=f"{body.action}_requested",
            outcome=outcome,
        ),
    )


def _schedule_power_command(
    request: Request,
    client_id: str,
    body: PowerActionBody,
    audit: Callable[[str], None],
):
    command_type = "SHUTDOWN" if body.action == "shutdown" else "RESTART"
    if command_type not in ALLOWED_COMMAND_TYPES:
        raise HTTPException(503, "Lệnh nguồn chưa được bật trên Server")

    command_id = f"cmd-{uuid.uuid4().hex[:16]}"
    delay_seconds = 20 if command_type == "RESTART" else 60
    parameter = {"delay_seconds": delay_seconds}
    _commands.create(command_id, client_id, command_type, parameter)
    result = request.app.state.runtime.commands.send_command(
        client_id=client_id,
        command_id=command_id,
        command_type=command_type,
        parameter=parameter,
    )
    if result["status"] != "SENT":
        _commands.set_failed(command_id, result["status"], result["detail"])
        audit("failed")
        raise HTTPException(409, result["detail"])

    audit("sent")
    row = _commands.get(command_id)
    if row is None:
        raise HTTPException(500, "Không đọc lại được bản ghi lệnh vừa tạo")
    return CommandOut.from_row(row)


@router.get("/sessions/{session_id}/files")
def list_files(
    session_id: str,
    request: Request,
    root_index: int | None = Query(None, ge=0),
    path: str = Query("", max_length=1024),
    user: AuthenticatedUser = Depends(require_roles("admin")),
):
    manager = _manager(request)
    session = _session(manager, session_id, user.user_id)
    try:
        return manager.list_files(session, root_index, path)
    except RemoteAccessError as exc:
        manager.audit_failure(session, "list_directory", path)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/preview")
def preview_file(
    session_id: str,
    body: FileOperationBody,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("admin", csrf=True)),
):
    manager = _manager(request)
    session = _session(manager, session_id, user.user_id)
    try:
        return manager.preview_file(session, body.root_index, body.path)
    except RemoteAccessError as exc:
        manager.audit_failure(session, "preview_file", body.path)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/download")
def download_file(
    session_id: str,
    body: FileOperationBody,
    request: Request,
    user: AuthenticatedUser = Depends(require_roles("admin", csrf=True)),
):
    manager = _manager(request)
    session = _session(manager, session_id, user.user_id)
    try:
        filename, content = manager.download_file(session, body.root_index, body.path)
    except RemoteAccessError as exc:
        manager.audit_failure(session, "download_file", body.path)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    safe_filename = os.path.basename(filename).replace("\r", "").replace("\n", "") or "download"
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(safe_filename)}"},
    )


@router.get("/audit")
def list_audit_events(
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    _: AuthenticatedUser = Depends(require_roles("admin")),
):
    _manager(request)
    return query_all(
        """
        SELECT audit_id, session_id, actor_user_id, client_id, action,
               target_path, outcome, file_size, occurred_at
        FROM remote_audit_events
        ORDER BY occurred_at DESC
        LIMIT %s
        """,
        (limit,),
    )
