"""Correlate authorized remote-access requests and persist metadata-only audits."""

from __future__ import annotations

import base64
import json
import logging
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from backend.database.db_connection import query_one, transaction
from backend.models.remote_screen_udp import MAX_FRAME_BYTES
from backend.server.connection_manager import ClientUnavailable, ConnectionManager
from backend.server.remote_screen_udp import RemoteScreenUdpServer

log = logging.getLogger(__name__)
MAX_SESSION_SECONDS = 15 * 60
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024
MAX_DOWNLOAD_CHUNKS = 200


class RemoteAccessError(RuntimeError):
    pass


@dataclass
class _Session:
    session_id: str
    user_id: int
    client_id: str
    expires_at: datetime
    udp_key: bytes = field(default_factory=lambda: secrets.token_bytes(32))
    peer_ip: str = ""


@dataclass
class _PendingRequest:
    session_id: str
    event: threading.Event = field(default_factory=threading.Event)
    result: dict | None = None
    error: str | None = None
    filename: str | None = None
    expected_size: int | None = None
    expected_chunks: int | None = None
    chunks: dict[int, bytes] = field(default_factory=dict)


class RemoteAccessManager:
    def __init__(
        self,
        udp_server: RemoteScreenUdpServer | None = None,
        udp_port: int = 9002,
    ) -> None:
        self.connections: ConnectionManager | None = None
        self.udp_server = udp_server
        self.udp_port = udp_port
        self.notify_user: Callable[[int, str, dict], None] | None = None
        self._lock = threading.RLock()
        self._sessions: dict[str, _Session] = {}
        self._pending: dict[str, _PendingRequest] = {}
        self._stop_event = threading.Event()
        self._expiry_thread: threading.Thread | None = None

    def bind(
        self,
        connections: ConnectionManager,
        notify_user: Callable[[int, str, dict], None],
    ) -> None:
        self.connections = connections
        self.notify_user = notify_user

    def start_expiry_worker(self) -> None:
        if self._expiry_thread and self._expiry_thread.is_alive():
            return
        self._stop_event.clear()
        self._expiry_thread = threading.Thread(
            target=self._expiry_loop,
            name="remote-session-expiry",
            daemon=True,
        )
        self._expiry_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            session_ids = list(self._sessions)
        for session_id in session_ids:
            self.end_session(session_id, reason="server_shutdown", wait_for_agent=False)
        if self._expiry_thread:
            self._expiry_thread.join(timeout=2)

    def stop_user(self, user_id: int) -> None:
        with self._lock:
            session_ids = [
                session.session_id
                for session in self._sessions.values()
                if session.user_id == user_id
            ]
        for session_id in session_ids:
            self.end_session(
                session_id,
                user_id=user_id,
                reason="admin_logged_out",
                wait_for_agent=False,
            )

    def stop_client(self, client_id: str, reason: str) -> None:
        with self._lock:
            sessions = [
                session
                for session in self._sessions.values()
                if session.client_id == client_id
            ]
        for session in sessions:
            try:
                self._finalize(session, "closed", reason, "success")
            except Exception:
                log.exception("Không thể kết thúc phiên remote access khi Agent ngoại tuyến")

    def start_session(self, *, user_id: int, client_id: str) -> dict:
        if self.connections is None:
            raise RemoteAccessError("Remote access chưa được khởi tạo")
        if self.udp_server is None:
            raise RemoteAccessError("UDP screen server chưa được khởi tạo")
        client_connection = self.connections.get_by_client(client_id)
        if client_connection is None:
            raise RemoteAccessError("Agent ngoại tuyến")
        session_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=MAX_SESSION_SECONDS)
        session = _Session(
            session_id,
            user_id,
            client_id,
            expires_at,
            peer_ip=client_connection.peer_ip,
        )
        with self._lock:
            if any(item.client_id == client_id for item in self._sessions.values()):
                raise RemoteAccessError("Agent đã có phiên remote access đang hoạt động")
            with transaction() as cur:
                cur.execute(
                    """
                    INSERT INTO remote_sessions
                        (session_id, actor_user_id, client_id, status, started_at, expires_at)
                    VALUES (%s, %s, %s, 'starting', UTC_TIMESTAMP(3), %s)
                    """,
                    (session_id, user_id, client_id, expires_at.replace(tzinfo=None)),
                )
            self._sessions[session_id] = session
        try:
            self.udp_server.register_session(
                session_id,
                client_id,
                session.peer_ip,
                session.udp_key,
                time.monotonic() + MAX_SESSION_SECONDS,
            )
            self._audit(session, "session_start", None, "pending")
            result = self._request(
                session,
                "start",
                {
                    "duration_seconds": MAX_SESSION_SECONDS,
                    "udp_port": self.udp_port,
                    "udp_key": base64.urlsafe_b64encode(session.udp_key).rstrip(b"=").decode("ascii"),
                },
                timeout=15,
            )
            with transaction() as cur:
                cur.execute(
                    "UPDATE remote_sessions SET status = 'active' WHERE session_id = %s",
                    (session_id,),
                )
            self._audit(session, "session_start", None, "success")
            return {
                "session_id": session_id,
                "client_id": client_id,
                "expires_at": expires_at.isoformat(),
                "status": "active",
                **result,
            }
        except Exception as exc:
            self._finalize(session, "failed", "session_start", str(exc))
            raise RemoteAccessError(str(exc)) from exc

    def end_session(
        self,
        session_id: str,
        *,
        user_id: int | None = None,
        reason: str = "admin_closed",
        wait_for_agent: bool = True,
    ) -> bool:
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None or (user_id is not None and session.user_id != user_id):
            return False
        if wait_for_agent:
            try:
                self._request(session, "stop", {}, timeout=5)
            except RemoteAccessError:
                log.info("Không nhận được xác nhận đóng phiên %s từ Agent", session_id)
        self._finalize(session, "closed", reason, "success")
        return True

    def list_files(self, session: _Session, root_index: int | None, path: str) -> dict:
        payload = self._request(
            session,
            "list",
            {"root_index": root_index, "path": path},
        )
        self._audit(session, "list_directory", path or None, "success")
        return payload

    def preview_file(self, session: _Session, root_index: int, path: str) -> dict:
        payload = self._request(
            session,
            "preview",
            {"root_index": root_index, "path": path},
        )
        self._audit(session, "preview_file", path, "success")
        return payload

    def download_file(self, session: _Session, root_index: int, path: str) -> tuple[str, bytes]:
        result = self._request(
            session,
            "download",
            {"root_index": root_index, "path": path},
            timeout=30,
        )
        filename = result.get("filename")
        content = result.get("content")
        if not isinstance(filename, str) or not isinstance(content, bytes):
            raise RemoteAccessError("Agent trả dữ liệu tải tệp không hợp lệ")
        self._audit(session, "download_file", path, "success", len(content))
        return filename, content

    def audit_failure(self, session: _Session, action: str, target_path: str | None) -> None:
        self._audit(session, action, target_path, "failed")

    def audit_action(self, session: _Session, action: str, outcome: str) -> None:
        self._audit(session, action, None, outcome)

    def audit_client_action(
        self,
        *,
        actor_user_id: int,
        client_id: str,
        action: str,
        outcome: str,
    ) -> None:
        self._write_audit(
            None,
            actor_user_id,
            client_id,
            action,
            None,
            outcome,
            None,
        )

    def get_owned_session(self, session_id: str, user_id: int) -> _Session:
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None or session.user_id != user_id:
            raise RemoteAccessError("Không tìm thấy phiên đang hoạt động")
        if datetime.now(timezone.utc) >= session.expires_at:
            self.end_session(session_id, user_id=user_id, reason="expired", wait_for_agent=False)
            raise RemoteAccessError("Phiên remote access đã hết hạn")
        return session

    def handle_agent_event(self, event: dict) -> None:
        data = event.get("data", {})
        session_id = data.get("session_id")
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None or session.client_id != data.get("client_id"):
            return

        kind = data.get("kind")
        if kind == "screen_error":
            self._notify(
                session,
                "remote_screen_error",
                {
                    "session_id": session.session_id,
                    "detail": data.get("detail", "Không thể chụp màn hình"),
                },
            )
            return
        if kind == "session_closed":
            reason = data.get("reason", "agent_closed")
            status = "expired" if reason == "expired" else "closed"
            self._finalize(session, status, reason, "success")
            return

        request_id = data.get("request_id")
        if not isinstance(request_id, str):
            return
        with self._lock:
            pending = self._pending.get(request_id)
        if pending is None or pending.session_id != session.session_id:
            return

        try:
            if kind == "response":
                if data.get("ok") is not True:
                    pending.error = str(data.get("error") or "Agent từ chối yêu cầu")
                else:
                    pending.result = data.get("payload") or {}
                pending.event.set()
            elif kind == "download_begin":
                size = data.get("size")
                chunks = data.get("chunk_count")
                expected_chunks = max(1, (size + 30 * 1024 - 1) // (30 * 1024)) if isinstance(size, int) else 0
                if (
                    not isinstance(size, int)
                    or isinstance(size, bool)
                    or size < 0
                    or size > MAX_DOWNLOAD_BYTES
                    or not isinstance(chunks, int)
                    or isinstance(chunks, bool)
                    or not 1 <= chunks <= MAX_DOWNLOAD_CHUNKS
                    or chunks != expected_chunks
                    or pending.expected_chunks is not None
                ):
                    pending.error = "Agent gửi thông tin tệp vượt giới hạn"
                    pending.event.set()
                else:
                    pending.expected_size = size
                    pending.expected_chunks = chunks
                    pending.filename = str(data.get("filename") or "download")
            elif kind == "download_chunk":
                index = data.get("chunk_index")
                encoded = data.get("content")
                if (
                    not isinstance(index, int)
                    or isinstance(index, bool)
                    or not isinstance(encoded, str)
                    or pending.expected_chunks is None
                    or not 0 <= index < pending.expected_chunks
                ):
                    raise ValueError("chunk không hợp lệ")
                chunk = base64.b64decode(encoded, validate=True)
                if len(chunk) > 30 * 1024 or index in pending.chunks:
                    raise ValueError("chunk vượt giới hạn hoặc bị lặp")
                pending.chunks[index] = chunk
                if sum(map(len, pending.chunks.values())) > MAX_DOWNLOAD_BYTES:
                    raise ValueError("tệp vượt giới hạn tải")
            elif kind == "download_end":
                if pending.expected_chunks is None or len(pending.chunks) != pending.expected_chunks:
                    raise ValueError("Tệp tải xuống không đầy đủ")
                content = b"".join(pending.chunks[index] for index in range(pending.expected_chunks))
                if len(content) != pending.expected_size:
                    raise ValueError("Kích thước tệp tải xuống không khớp")
                pending.result = {"filename": pending.filename, "content": content}
                pending.event.set()
        except (ValueError, KeyError) as exc:
            pending.error = f"Agent trả dữ liệu truyền tệp không hợp lệ: {exc}"
            pending.event.set()

    def _request(
        self,
        session: _Session,
        action: str,
        extra: dict,
        timeout: float = 15,
    ) -> dict:
        if self.connections is None:
            raise RemoteAccessError("Remote access chưa được khởi tạo")
        self.get_owned_session(session.session_id, session.user_id)
        request_id = uuid.uuid4().hex
        pending = _PendingRequest(session.session_id)
        with self._lock:
            self._pending[request_id] = pending
        command = {
            "type": "command",
            "data": {
                "command_id": f"ra-{request_id[:24]}",
                "client_id": session.client_id,
                "command_type": "REMOTE_ACCESS",
                "sent_at": datetime.now(timezone.utc).isoformat(),
                "parameter": {
                    "action": action,
                    "request_id": request_id,
                    "session_id": session.session_id,
                    **extra,
                },
            },
        }
        try:
            self.connections.send_bytes(
                session.client_id,
                (json.dumps(command, separators=(",", ":")) + "\n").encode("utf-8"),
            )
        except (ClientUnavailable, OSError) as exc:
            with self._lock:
                self._pending.pop(request_id, None)
            raise RemoteAccessError("Agent ngoại tuyến hoặc không thể gửi yêu cầu") from exc
        try:
            if not pending.event.wait(timeout):
                raise RemoteAccessError("Agent không phản hồi trước khi hết thời gian chờ")
            if pending.error:
                raise RemoteAccessError(pending.error)
            return pending.result or {}
        finally:
            with self._lock:
                self._pending.pop(request_id, None)

    def handle_udp_frame(self, session_id: str, client_id: str, frame: bytes) -> None:
        if len(frame) > MAX_FRAME_BYTES:
            return
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None or session.client_id != client_id or self.notify_user is None:
            return
        self.notify_user(
            session.user_id,
            "remote_screen_frame",
            {
                "session_id": session.session_id,
                "client_id": session.client_id,
                "frame": base64.b64encode(frame).decode("ascii"),
                "captured_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    def _audit(
        self,
        session: _Session,
        action: str,
        target_path: str | None,
        outcome: str,
        file_size: int | None = None,
    ) -> None:
        self._write_audit(
            session.session_id,
            session.user_id,
            session.client_id,
            action,
            target_path,
            outcome,
            file_size,
        )

    @staticmethod
    def _write_audit(
        session_id: str | None,
        actor_user_id: int,
        client_id: str,
        action: str,
        target_path: str | None,
        outcome: str,
        file_size: int | None,
    ) -> None:
        with transaction() as cur:
            cur.execute(
                """
                INSERT INTO remote_audit_events
                    (session_id, actor_user_id, client_id, action, target_path,
                     outcome, file_size, occurred_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, UTC_TIMESTAMP(3))
                """,
                (
                    session_id,
                    actor_user_id,
                    client_id,
                    action,
                    (target_path or "")[:1024] or None,
                    outcome[:32],
                    file_size,
                ),
            )

    def _finalize(self, session: _Session, status: str, reason: str, outcome: str) -> None:
        with self._lock:
            if self._sessions.pop(session.session_id, None) is None:
                return
        if self.udp_server is not None:
            self.udp_server.unregister_session(session.session_id)
        with transaction() as cur:
            cur.execute(
                """
                UPDATE remote_sessions
                SET status = %s, ended_at = UTC_TIMESTAMP(3), end_reason = %s
                WHERE session_id = %s AND ended_at IS NULL
                """,
                (status, reason[:64], session.session_id),
            )
        self._audit(session, f"session_{status}", None, outcome)
        self._notify(
            session,
            "remote_session_closed",
            {"session_id": session.session_id, "client_id": session.client_id, "reason": reason},
        )
        with self._lock:
            for pending in self._pending.values():
                if pending.session_id == session.session_id and not pending.event.is_set():
                    pending.error = "Phiên remote access đã đóng"
                    pending.event.set()

    def _notify(self, session: _Session, event_type: str, payload: dict) -> None:
        if self.notify_user:
            self.notify_user(session.user_id, event_type, payload)

    def _expiry_loop(self) -> None:
        while not self._stop_event.wait(1):
            now = datetime.now(timezone.utc)
            with self._lock:
                expired = [item for item in self._sessions.values() if now >= item.expires_at]
            for session in expired:
                if self.connections is not None:
                    self._send_stop_without_wait(session)
                self._finalize(session, "expired", "expired", "success")

    def _send_stop_without_wait(self, session: _Session) -> None:
        if self.connections is None:
            return
        command = {
            "type": "command",
            "data": {
                "command_id": f"ra-stop-{uuid.uuid4().hex[:16]}",
                "client_id": session.client_id,
                "command_type": "REMOTE_ACCESS",
                "sent_at": datetime.now(timezone.utc).isoformat(),
                "parameter": {
                    "action": "stop",
                    "request_id": uuid.uuid4().hex,
                    "session_id": session.session_id,
                },
            },
        }
        try:
            self.connections.send_bytes(
                session.client_id,
                (json.dumps(command, separators=(",", ":")) + "\n").encode("utf-8"),
            )
        except (ClientUnavailable, OSError):
            pass


def get_remote_session_record(session_id: str, user_id: int) -> dict | None:
    return query_one(
        """
        SELECT session_id, actor_user_id, client_id, status, expires_at
        FROM remote_sessions
        WHERE session_id = %s AND actor_user_id = %s
        """,
        (session_id, user_id),
    )
