"""Admin TCP Server (newline-delimited JSON RPC + real-time event push).

Thay thế hoàn toàn HTTP REST + WebSocket cho Electron Desktop App.
Mặc định lắng nghe cổng ADMIN_TCP_PORT=9001.
"""

from __future__ import annotations

import base64
import datetime
import decimal
import json
import logging
import os
import re
import secrets
import socket
import ssl
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Any

import mysql.connector

from backend.api.schemas.client_schema import ClientOut
from backend.api.schemas.command_schema import CommandOut
from backend.api.schemas.metrics_schema import MetricOut
from backend.auth import repository as auth_repository
from backend.auth.dependencies import AuthenticatedUser, session_lifetime_hours
from backend.auth.security import (
    burn_password_check,
    hash_password,
    new_session_token,
    token_digest,
    verify_password,
)
from backend.database import db_connection
from backend.database.db_connection import query_all
from backend.repositories.client_repository import ClientRepository
from backend.repositories.command_repository import MAX_LIMIT as CMD_MAX_LIMIT, CommandRepository
from backend.repositories.metrics_repository import MAX_LIMIT as METRIC_MAX_LIMIT, MetricsRepository
from backend.server.command_manager import (
    ALLOWED_COMMAND_TYPES,
    PROCESS_CONTROL_COMMAND_TYPES,
    validate_command_parameter,
)
from backend.services.remote_access import RemoteAccessError, get_remote_session_record

log = logging.getLogger(__name__)

USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{3,64}$")
VALID_ROLES = {"viewer", "operator", "admin"}
_REMOTE_POWER_COMMANDS = frozenset({"SHUTDOWN", "RESTART"})
LOGIN_LIMIT = 8
LOGIN_WINDOW_SECONDS = 900
MAX_ADMIN_MESSAGE_BYTES = 65_536
MAX_ADMIN_RESPONSE_BYTES = 1_048_576


class RpcError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    if isinstance(obj, bytes):
        return base64.b64encode(obj).decode("ascii")
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _dump_line(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, default=_json_default, ensure_ascii=False) + "\n").encode("utf-8")


class _AdminClientConn:
    def __init__(self, sock: socket.socket, addr: tuple[str, int]) -> None:
        self.sock = sock
        self.addr = addr
        self.send_lock = threading.Lock()
        self.user_id: int | None = None

    def send(self, payload: dict[str, Any]) -> bool:
        data = _dump_line(payload)
        if len(data) > MAX_ADMIN_RESPONSE_BYTES:
            log.warning("bỏ thông điệp Admin TCP vượt giới hạn (%s bytes)", len(data))
            return False
        with self.send_lock:
            try:
                self.sock.sendall(data)
                return True
            except OSError:
                return False


class AdminTcpServer:
    """TCP Server phục vụ RPC và đẩy sự kiện real-time cho Admin Desktop App."""

    def __init__(
        self,
        runtime: Any,
        remote_access: Any,
        ssl_context: ssl.SSLContext,
        host: str | None = None,
        port: int | None = None,
    ) -> None:
        self.runtime = runtime
        self.remote_access = remote_access
        self.host = host or os.environ.get("ADMIN_TCP_HOST", os.environ.get("TCP_HOST", "0.0.0.0"))
        self.port = int(port if port is not None else os.environ.get("ADMIN_TCP_PORT", "9001"))
        self.ssl_context = ssl_context

        self._clients_repo = ClientRepository()
        self._commands_repo = CommandRepository()
        self._metrics_repo = MetricsRepository()

        self._server_sock: socket.socket | None = None
        self._stop_event = threading.Event()
        self._accept_thread: threading.Thread | None = None
        self._conns_lock = threading.Lock()
        self._conns: set[_AdminClientConn] = set()

        self._login_failures: dict[str, deque[float]] = defaultdict(deque)
        self._login_failures_lock = threading.Lock()

    @property
    def active_connections(self) -> int:
        with self._conns_lock:
            return sum(1 for c in self._conns if c.user_id is not None)

    def start_background(self) -> None:
        self._open_listener()
        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="AdminTcp-Accept",
            daemon=True,
        )
        self._accept_thread.start()
        log.info("Admin TCP Server lắng nghe %s:%s", self.host, self.port)

    def stop(self) -> None:
        self._stop_event.set()
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None
        with self._conns_lock:
            conns = list(self._conns)
            self._conns.clear()
        for conn in conns:
            try:
                conn.sock.close()
            except OSError:
                pass

    def _open_listener(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(64)
        sock.settimeout(1.0)
        self.port = sock.getsockname()[1]
        self._server_sock = sock

    def _accept_loop(self) -> None:
        assert self._server_sock is not None
        while not self._stop_event.is_set():
            try:
                raw_sock, addr = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            try:
                raw_sock.settimeout(10.0)
                raw_sock = self.ssl_context.wrap_socket(raw_sock, server_side=True)
                raw_sock.settimeout(None)
                raw_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError as exc:
                log.warning("Lỗi handshake Admin TCP từ %s: %s", addr, exc)
                try:
                    raw_sock.close()
                except OSError:
                    pass
                continue

            conn = _AdminClientConn(raw_sock, addr)
            with self._conns_lock:
                self._conns.add(conn)
            threading.Thread(
                target=self._handle_conn,
                args=(conn,),
                name=f"AdminTcp-{addr[0]}:{addr[1]}",
                daemon=True,
            ).start()

    def _handle_conn(self, conn: _AdminClientConn) -> None:
        buffer = b""
        try:
            while not self._stop_event.is_set():
                chunk = conn.sock.recv(65536)
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if len(line) > MAX_ADMIN_MESSAGE_BYTES:
                        log.warning("Thông điệp Admin TCP vượt giới hạn từ %s", conn.addr)
                        return
                    text = line.decode("utf-8", errors="replace").strip()
                    if not text:
                        continue
                    self._process_line(conn, text)
                if len(buffer) > MAX_ADMIN_MESSAGE_BYTES:
                    log.warning("Bộ đệm Admin TCP vượt giới hạn từ %s", conn.addr)
                    return
        except OSError:
            pass
        finally:
            with self._conns_lock:
                self._conns.discard(conn)
            try:
                conn.sock.close()
            except OSError:
                pass

    def push_event(self, event: dict[str, Any]) -> None:
        """Đẩy sự kiện broadcast tới mọi Admin đang đăng nhập."""
        with self._conns_lock:
            targets = [c for c in self._conns if c.user_id is not None]
        for conn in targets:
            conn.send({"event": event})

    def push_user_event(self, user_id: int, event: dict[str, Any]) -> None:
        """Đẩy sự kiện tới các kết nối của một user cụ thể (vd: REMOTE_FRAME)."""
        with self._conns_lock:
            targets = [c for c in self._conns if c.user_id == user_id]
        for conn in targets:
            conn.send({"event": event})

    def _process_line(self, conn: _AdminClientConn, text: str) -> None:
        req_id = None
        try:
            msg = json.loads(text)
            if not isinstance(msg, dict):
                raise RpcError("Payload phải là JSON object", 400)
            req_id = msg.get("id")
            action = str(msg.get("action") or "").strip()
            params = msg.get("params") or {}
            token = msg.get("token")
            if not isinstance(params, dict):
                raise RpcError("params phải là JSON object", 400)
            result = self._dispatch(conn, action, params, token)
            response = {"id": req_id, "ok": True, "data": result}
            if len(_dump_line(response)) > MAX_ADMIN_RESPONSE_BYTES:
                response = {
                    "id": req_id,
                    "ok": False,
                    "status": 413,
                    "error": "Kết quả RPC vượt giới hạn kích thước 1 MiB",
                }
            conn.send(response)
        except RpcError as exc:
            conn.send({"id": req_id, "ok": False, "status": exc.status, "error": exc.message})
        except mysql.connector.Error as exc:
            log.error("Lỗi MySQL trong Admin TCP RPC: %s", exc)
            conn.send({"id": req_id, "ok": False, "status": 503, "error": "Cơ sở dữ liệu không khả dụng"})
        except Exception as exc:  # noqa: BLE001
            log.exception("Lỗi nội bộ Admin TCP RPC")
            conn.send({"id": req_id, "ok": False, "status": 500, "error": str(exc)})

    def _authenticate(
        self,
        conn: _AdminClientConn,
        token: str | None,
        *roles: str,
    ) -> tuple[AuthenticatedUser, str]:
        if not token:
            raise RpcError("Chưa đăng nhập", 401)
        digest = token_digest(token)
        row = auth_repository.get_active_session(digest)
        if row is None:
            raise RpcError("Phiên đăng nhập đã hết hạn", 401)
        user = AuthenticatedUser(
            user_id=int(row["user_id"]),
            username=str(row["username"]),
            role=str(row["role"]),
        )
        if roles and user.role not in roles:
            raise RpcError("Không có quyền thực hiện thao tác này", 403)
        conn.user_id = user.user_id
        return user, digest

    def _login_is_limited(self, client_ip: str) -> bool:
        now = time.monotonic()
        with self._login_failures_lock:
            for address, failures in list(self._login_failures.items()):
                while failures and now - failures[0] >= LOGIN_WINDOW_SECONDS:
                    failures.popleft()
                if not failures:
                    self._login_failures.pop(address, None)
            return len(self._login_failures[client_ip]) >= LOGIN_LIMIT

    def _record_login_failure(self, client_ip: str) -> None:
        with self._login_failures_lock:
            self._login_failures[client_ip].append(time.monotonic())

    def _dispatch(
        self,
        conn: _AdminClientConn,
        action: str,
        params: dict[str, Any],
        token: str | None,
    ) -> Any:
        if action == "health.get":
            db_ok = db_connection.ping()
            return {
                "status": "ok" if db_ok else "degraded",
                "database": db_ok,
                "tcp_port": self.runtime.server.bound_port,
                "admin_tcp_port": self.port,
                "websocket_clients": self.active_connections,
            }

        if action == "auth.login":
            client_ip = conn.addr[0]
            if self._login_is_limited(client_ip):
                raise RpcError("Quá nhiều lần đăng nhập thất bại; thử lại sau 15 phút", 429)
            username = str(params.get("username") or "").strip().lower()
            password = str(params.get("password") or "")
            if len(username) < 3 or not password:
                raise RpcError("Tên đăng nhập hoặc mật khẩu không hợp lệ", 422)
            user = auth_repository.get_user_by_username(username)
            if user is None:
                burn_password_check(password)
                self._record_login_failure(client_ip)
                raise RpcError("Tên đăng nhập hoặc mật khẩu không đúng", 401)
            if not bool(user["is_active"]) or not verify_password(password, user["password_hash"]):
                self._record_login_failure(client_ip)
                raise RpcError("Tên đăng nhập hoặc mật khẩu không đúng", 401)
            with self._login_failures_lock:
                self._login_failures.pop(client_ip, None)
            lifetime_hours = session_lifetime_hours()
            session_token = new_session_token()
            csrf_token = secrets.token_urlsafe(32)
            auth_repository.create_session(
                int(user["user_id"]),
                token_digest(session_token),
                csrf_token,
                lifetime_hours,
            )
            conn.user_id = int(user["user_id"])
            return {
                "user": {
                    "user_id": int(user["user_id"]),
                    "username": user["username"],
                    "role": user["role"],
                    "is_active": bool(user["is_active"]),
                },
                "csrf_token": csrf_token,
                "session_token": session_token,
            }

        if action == "auth.me":
            user, _ = self._authenticate(conn, token, "viewer", "operator", "admin")
            return {
                "user": {
                    "user_id": user.user_id,
                    "username": user.username,
                    "role": user.role,
                },
                "csrf_token": "tcp-ipc",
            }

        if action == "auth.logout":
            user, session_hash = self._authenticate(conn, token, "viewer", "operator", "admin")
            self.remote_access.stop_user(user.user_id)
            auth_repository.revoke_session(session_hash)
            conn.user_id = None
            return {"ok": True}

        if action == "users.list":
            self._authenticate(conn, token, "admin")
            return [
                {
                    "user_id": int(u["user_id"]),
                    "username": u["username"],
                    "role": u["role"],
                    "is_active": bool(u["is_active"]),
                    "created_at": u["created_at"],
                }
                for u in auth_repository.list_users()
            ]

        if action == "users.create":
            self._authenticate(conn, token, "admin")
            username = str(params.get("username") or "").strip().lower()
            password = str(params.get("password") or "")
            role = str(params.get("role") or "")
            if not USERNAME_PATTERN.fullmatch(username):
                raise RpcError("Tên đăng nhập chỉ gồm 3–64 ký tự hợp lệ", 422)
            if role not in VALID_ROLES:
                raise RpcError("Vai trò không hợp lệ", 422)
            try:
                password_hash = hash_password(password)
            except ValueError as exc:
                raise RpcError(str(exc), 422) from exc
            try:
                user_id = auth_repository.create_user(username, password_hash, role)
            except mysql.connector.IntegrityError as exc:
                raise RpcError("Tên đăng nhập đã tồn tại", 409) from exc
            created = auth_repository.get_user_by_id(user_id)
            if created is None:
                raise RpcError("Không thể đọc lại tài khoản vừa tạo", 500)
            return {
                "user_id": int(created["user_id"]),
                "username": created["username"],
                "role": created["role"],
                "is_active": bool(created["is_active"]),
            }

        if action == "users.update":
            current_user, _ = self._authenticate(conn, token, "admin")
            username = str(params.get("username") or "").strip().lower()
            role = params.get("role")
            is_active = params.get("is_active")
            if role is None and is_active is None:
                raise RpcError("Cần cung cấp role hoặc is_active", 422)
            if username == current_user.username and is_active is False:
                raise RpcError("Không thể vô hiệu hóa tài khoản đang đăng nhập", 409)
            if username == current_user.username and role not in (None, "admin"):
                raise RpcError("Không thể tự hạ quyền admin", 409)
            try:
                updated = auth_repository.set_user_access(username, role, is_active)
            except ValueError as exc:
                raise RpcError(str(exc), 409) from exc
            if not updated:
                raise RpcError("Không tìm thấy tài khoản", 404)
            row = auth_repository.get_user_by_username(username)
            if row is None:
                raise RpcError("Không tìm thấy tài khoản", 404)
            return {
                "user_id": int(row["user_id"]),
                "username": row["username"],
                "role": row["role"],
                "is_active": bool(row["is_active"]),
            }

        if action == "clients.list":
            self._authenticate(conn, token, "viewer", "operator", "admin")
            status = params.get("status")
            return [ClientOut.from_row(row).model_dump() for row in self._clients_repo.list_all(status)]

        if action == "clients.metrics":
            self._authenticate(conn, token, "viewer", "operator", "admin")
            client_id = str(params.get("client_id") or "")
            limit = min(METRIC_MAX_LIMIT, max(1, int(params.get("limit", 100))))
            if not self._clients_repo.exists(client_id):
                raise RpcError("Không tìm thấy máy", 404)
            return [MetricOut.from_row(row).model_dump() for row in self._metrics_repo.list_for_client(client_id, limit)]

        if action == "commands.list":
            self._authenticate(conn, token, "viewer", "operator", "admin")
            client_id = params.get("client_id")
            limit = min(CMD_MAX_LIMIT, max(1, int(params.get("limit", 100))))
            self._commands_repo.expire_pending()
            return [CommandOut.from_row(row).model_dump() for row in self._commands_repo.list_recent(client_id, limit)]

        if action == "commands.get":
            self._authenticate(conn, token, "viewer", "operator", "admin")
            command_id = str(params.get("command_id") or "")
            row = self._commands_repo.get(command_id)
            if row is None:
                raise RpcError("Không tìm thấy lệnh", 404)
            return CommandOut.from_row(row).model_dump()

        if action == "commands.send":
            user, _ = self._authenticate(conn, token, "operator", "admin")
            client_id = str(params.get("client_id") or "")
            command_type = str(params.get("command_type") or "")
            parameter = params.get("parameter") or {}
            if command_type in PROCESS_CONTROL_COMMAND_TYPES and user.role != "admin":
                raise RpcError("Chỉ Admin mới được quản lý tiến trình", 403)
            if command_type in _REMOTE_POWER_COMMANDS:
                raise RpcError("SHUTDOWN/RESTART chỉ được gửi qua remote access dành cho Admin", 422)
            if command_type not in ALLOWED_COMMAND_TYPES:
                raise RpcError(f"command_type phải thuộc {sorted(ALLOWED_COMMAND_TYPES)}", 422)
            if command_type in PROCESS_CONTROL_COMMAND_TYPES:
                if len(os.environ.get("PROCESS_CONTROL_TOKEN", "")) < 32:
                    raise RpcError("Process control chưa được bật trên máy chủ", 503)
                invalid = validate_command_parameter(command_type, parameter)
                if invalid:
                    raise RpcError(invalid, 422)
            if not self._clients_repo.exists(client_id):
                raise RpcError("Không tìm thấy máy", 404)

            command_id = f"cmd-{uuid.uuid4().hex[:16]}"
            self._commands_repo.create(command_id, client_id, command_type, parameter)
            result = self.runtime.commands.send_command(
                client_id=client_id,
                command_id=command_id,
                command_type=command_type,
                parameter=parameter,
            )
            if result["status"] != "SENT":
                self._commands_repo.set_failed(command_id, result["status"], result["detail"])
                raise RpcError(result["detail"], 409)
            return CommandOut.from_row(self._commands_repo.get(command_id)).model_dump()

        if action == "remote.start":
            user, _ = self._authenticate(conn, token, "admin")
            self._require_remote_enabled()
            client_id = str(params.get("client_id") or "")
            try:
                return self.remote_access.start_session(user_id=user.user_id, client_id=client_id)
            except RemoteAccessError as exc:
                raise RpcError(str(exc), 409) from exc

        if action == "remote.stop":
            user, _ = self._authenticate(conn, token, "admin")
            self._require_remote_enabled()
            session_id = str(params.get("session_id") or "")
            try:
                session = self.remote_access.get_owned_session(session_id, user.user_id)
            except RemoteAccessError:
                session = None
            if session is None:
                record = get_remote_session_record(session_id, user.user_id)
                if record is None:
                    raise RpcError("Không tìm thấy phiên", 404)
                return {"session_id": session_id, "status": record["status"]}
            self.remote_access.end_session(session_id, user_id=user.user_id, reason="admin_closed")
            return {"session_id": session_id, "status": "closed"}

        if action in {"remote.power", "remote.client_power"}:
            user, _ = self._authenticate(conn, token, "admin")
            self._require_remote_enabled()
            power_action = str(params.get("action") or "")
            if power_action not in {"shutdown", "restart"}:
                raise RpcError("action phải là shutdown hoặc restart", 422)
            command_type = "SHUTDOWN" if power_action == "shutdown" else "RESTART"
            if command_type not in ALLOWED_COMMAND_TYPES:
                raise RpcError("Lệnh nguồn chưa được bật trên Server", 503)

            if action == "remote.power":
                session_id = str(params.get("session_id") or "")
                try:
                    session = self.remote_access.get_owned_session(session_id, user.user_id)
                except RemoteAccessError as exc:
                    raise RpcError(str(exc), 404) from exc
                client_id = session.client_id
                audit_fn = lambda outcome: self.remote_access.audit_action(
                    session, f"{power_action}_requested", outcome
                )
            else:
                client_id = str(params.get("client_id") or "")
                if not self._clients_repo.exists(client_id):
                    raise RpcError("Không tìm thấy máy", 404)
                audit_fn = lambda outcome: self.remote_access.audit_client_action(
                    actor_user_id=user.user_id,
                    client_id=client_id,
                    action=f"{power_action}_requested",
                    outcome=outcome,
                )

            command_id = f"cmd-{uuid.uuid4().hex[:16]}"
            delay_seconds = 20 if command_type == "RESTART" else 60
            parameter = {"delay_seconds": delay_seconds}
            self._commands_repo.create(command_id, client_id, command_type, parameter)
            result = self.runtime.commands.send_command(
                client_id=client_id,
                command_id=command_id,
                command_type=command_type,
                parameter=parameter,
            )
            if result["status"] != "SENT":
                self._commands_repo.set_failed(command_id, result["status"], result["detail"])
                audit_fn("failed")
                raise RpcError(result["detail"], 409)
            audit_fn("sent")
            row = self._commands_repo.get(command_id)
            if row is None:
                raise RpcError("Không đọc lại được bản ghi lệnh vừa tạo", 500)
            return CommandOut.from_row(row).model_dump()

        if action == "remote.audit":
            self._authenticate(conn, token, "admin")
            self._require_remote_enabled()
            limit = min(500, max(1, int(params.get("limit", 20))))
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

        if action == "remote.files":
            user, _ = self._authenticate(conn, token, "admin")
            self._require_remote_enabled()
            session_id = str(params.get("session_id") or "")
            root_index = params.get("root_index")
            path = str(params.get("path") or "")
            try:
                session = self.remote_access.get_owned_session(session_id, user.user_id)
                return self.remote_access.list_files(session, root_index, path)
            except RemoteAccessError as exc:
                raise RpcError(str(exc), 400) from exc

        if action == "remote.preview":
            user, _ = self._authenticate(conn, token, "admin")
            self._require_remote_enabled()
            session_id = str(params.get("session_id") or "")
            root_index = int(params.get("root_index", 0))
            path = str(params.get("path") or "")
            try:
                session = self.remote_access.get_owned_session(session_id, user.user_id)
                return self.remote_access.preview_file(session, root_index, path)
            except RemoteAccessError as exc:
                raise RpcError(str(exc), 400) from exc

        if action == "remote.download":
            user, _ = self._authenticate(conn, token, "admin")
            self._require_remote_enabled()
            session_id = str(params.get("session_id") or "")
            root_index = int(params.get("root_index", 0))
            path = str(params.get("path") or "")
            try:
                session = self.remote_access.get_owned_session(session_id, user.user_id)
                filename, content = self.remote_access.download_file(session, root_index, path)
            except RemoteAccessError as exc:
                raise RpcError(str(exc), 400) from exc
            return {
                "filename": os.path.basename(filename) or "download",
                "content_b64": base64.b64encode(content).decode("ascii"),
            }

        raise RpcError(f"Không hỗ trợ action '{action}'", 404)

    def _require_remote_enabled(self) -> None:
        if not self.runtime.config.agent_token or not self.runtime.config.tls_certfile or not self.runtime.config.tls_keyfile:
            raise RpcError("Remote access cần bật AGENT_TOKEN và TLS TCP trên Server", 503)
