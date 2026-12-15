"""Opt-in, visibly active, read-only remote screen and allowlisted file access."""

from __future__ import annotations

import base64
import ctypes
import io
import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Callable

from PIL import Image, ImageGrab

from backend.models.remote_screen_udp import MAX_FRAME_BYTES, build_frame_packets
from backend.agent.tcp_client import TcpClient

log = logging.getLogger(__name__)
MAX_SESSION_SECONDS = 15 * 60
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024
MAX_PREVIEW_BYTES = 8 * 1024
DOWNLOAD_CHUNK_BYTES = 30 * 1024
SAFE_PREVIEW_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".log"}
MAX_FRAME_DIMENSIONS = (3072, 1980)
MIN_FRAME_LONG_EDGE = 640
# Ưu tiên 4:4:4 (subsampling=0) để chữ/UI sắc nét; chỉ lùi về 4:2:0 trước khi giảm độ phân giải.
FRAME_ENCODING_PROFILES = (
    (88, 0),
    (82, 0),
    (76, 0),
    (70, 0),
    (76, 2),
    (68, 2),
    (60, 2),
    (52, 2),
    (46, 2),
)
UDP_PACING_BURST_PACKETS = 32
UDP_PACING_DELAY_SECONDS = 0.001
_DPI_AWARENESS_CONFIGURED = False


def _ensure_windows_dpi_awareness() -> None:
    global _DPI_AWARENESS_CONFIGURED
    if _DPI_AWARENESS_CONFIGURED or sys.platform != "win32":
        return
    _DPI_AWARENESS_CONFIGURED = True
    try:
        user32 = ctypes.windll.user32
        if hasattr(user32, "SetProcessDpiAwarenessContext"):
            if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class RemoteAccessError(ValueError):
    pass


class AgentRemoteAccess:
    def __init__(
        self,
        client: TcpClient,
        client_id: str,
        token: str,
        *,
        enabled: bool,
        consented: bool,
        file_roots: list[str],
        set_tray_session: Callable[[bool, str], None] | None = None,
    ) -> None:
        self.client = client
        self.client_id = client_id
        self.token = token
        self.enabled = enabled and consented
        self.set_tray_session = set_tray_session
        self.file_roots = self._normalize_roots(file_roots)
        self._lock = threading.Lock()
        self._session_id: str | None = None
        self._expires_at = 0.0
        self._screen_enabled = False
        self._udp_port: int | None = None
        self._udp_key: bytes | None = None
        self._frame_sequence = 0
        self._stop_event = threading.Event()
        self._screen_thread: threading.Thread | None = None

    @staticmethod
    def _normalize_roots(roots: list[str]) -> list[Path]:
        normalized = []
        for raw_root in roots:
            root = Path(raw_root).expanduser().resolve(strict=True)
            if not root.is_dir():
                raise ValueError(f"AGENT_FILE_ROOTS phải trỏ tới thư mục: {raw_root}")
            if root not in normalized:
                normalized.append(root)
        return normalized

    def handle_command(self, parameter: dict) -> tuple[str, str, int]:
        action = parameter.get("action")
        session_id = parameter.get("session_id")
        request_id = parameter.get("request_id")
        if not isinstance(request_id, str) or len(request_id) > 64:
            return "FAILED", "request_id không hợp lệ", 1
        if not isinstance(session_id, str) or len(session_id) > 64:
            self._send_response(request_id, session_id or "", False, error="session_id không hợp lệ")
            return "FAILED", "session_id không hợp lệ", 1

        try:
            if action == "start":
                self._start(session_id, request_id, parameter)
            elif action == "stop":
                self._send_response(request_id, session_id, True, {"closed": True})
                self._stop(session_id, "admin_closed")
            else:
                self._require_active_session(session_id)
                if action == "list":
                    payload = self._list_directory(parameter)
                    self._send_response(request_id, session_id, True, payload)
                elif action == "preview":
                    payload = self._preview_file(parameter)
                    self._send_response(request_id, session_id, True, payload)
                elif action == "download":
                    self._download_file(request_id, session_id, parameter)
                else:
                    raise RemoteAccessError("Thao tác không được hỗ trợ")
        except (OSError, ValueError, UnicodeError) as exc:
            self._send_response(request_id, session_id, False, error=str(exc))
            return "FAILED", str(exc), 1
        return "SUCCESS", f"REMOTE_ACCESS {action}", 0

    def stop_local(self) -> None:
        with self._lock:
            session_id = self._session_id
        if session_id:
            self._stop(session_id, "stopped_on_agent")

    def stop_all(self) -> None:
        self.stop_local()

    def _start(self, session_id: str, request_id: str, parameter: dict) -> None:
        if not self.enabled:
            raise RemoteAccessError("Agent chưa được chủ máy cho phép remote access")
        duration = parameter.get("duration_seconds")
        if isinstance(duration, bool) or not isinstance(duration, int) or not 1 <= duration <= MAX_SESSION_SECONDS:
            raise RemoteAccessError("Thời lượng phiên không hợp lệ")
        udp_port = parameter.get("udp_port")
        encoded_key = parameter.get("udp_key")
        if (
            isinstance(udp_port, bool)
            or not isinstance(udp_port, int)
            or not 1 <= udp_port <= 65535
            or not isinstance(encoded_key, str)
            or len(encoded_key) > 128
        ):
            raise RemoteAccessError("Cấu hình UDP cho phiên không hợp lệ")
        try:
            udp_key = base64.b64decode(
                encoded_key + "=" * (-len(encoded_key) % 4),
                altchars=b"-_",
                validate=True,
            )
        except (ValueError, base64.binascii.Error) as exc:
            raise RemoteAccessError("Khóa UDP cho phiên không hợp lệ") from exc
        if len(udp_key) != 32:
            raise RemoteAccessError("Khóa UDP cho phiên không hợp lệ")
        with self._lock:
            if self._session_id and self._expires_at > time.monotonic():
                raise RemoteAccessError("Agent đang có phiên remote access khác")
            self._session_id = session_id
            self._expires_at = time.monotonic() + duration
            self._screen_enabled = True
            self._udp_port = udp_port
            self._udp_key = udp_key
            self._frame_sequence = 0
            self._stop_event.clear()
        if self.set_tray_session:
            self.set_tray_session(True, session_id)
        else:
            log.warning("REMOTE SESSION ACTIVE: %s", session_id)
        self._send_response(request_id, session_id, True, {"started": True})
        self._screen_thread = threading.Thread(
            target=self._screen_loop,
            args=(session_id,),
            name=f"remote-screen-{session_id[:8]}",
            daemon=True,
        )
        self._screen_thread.start()

    def _screen_loop(self, session_id: str) -> None:
        udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            while not self._stop_event.is_set():
                with self._lock:
                    if self._session_id != session_id or self._expires_at <= time.monotonic():
                        break
                    screen_enabled = self._screen_enabled
                    udp_port = self._udp_port
                    udp_key = self._udp_key
                if screen_enabled:
                    try:
                        if udp_port is None or udp_key is None:
                            raise RemoteAccessError("UDP phiên remote chưa được khởi tạo")
                        frame = self._capture_frame()
                        self._frame_sequence += 1
                        packets = build_frame_packets(
                            session_id,
                            self._frame_sequence,
                            frame,
                            udp_key,
                        )
                        for packet_index, packet in enumerate(packets, start=1):
                            udp_socket.sendto(packet, (self.client.host, udp_port))
                            if (
                                len(packets) > UDP_PACING_BURST_PACKETS
                                and packet_index % UDP_PACING_BURST_PACKETS == 0
                            ):
                                time.sleep(UDP_PACING_DELAY_SECONDS)
                    except Exception as exc:
                        log.warning("Không thể truyền màn hình qua UDP: %s", exc)
                        detail = str(exc).strip() or "Không thể chụp màn hình trên Agent"
                        self._send({
                            "kind": "screen_error",
                            "session_id": session_id,
                            "detail": detail[:300],
                        })
                if self._stop_event.wait(1.0):
                    break
        finally:
            udp_socket.close()
            self._stop(session_id, "expired")

    @staticmethod
    def _capture_frame() -> bytes:
        _ensure_windows_dpi_awareness()
        image = ImageGrab.grab().convert("RGB")
        image.thumbnail(MAX_FRAME_DIMENSIONS, Image.Resampling.LANCZOS)
        while True:
            for quality, subsampling in FRAME_ENCODING_PROFILES:
                output = io.BytesIO()
                image.save(
                    output,
                    format="JPEG",
                    quality=quality,
                    subsampling=subsampling,
                    optimize=True,
                )
                frame = output.getvalue()
                if len(frame) <= MAX_FRAME_BYTES:
                    return frame

            longest_edge = max(image.size)
            if longest_edge <= MIN_FRAME_LONG_EDGE:
                break
            scale = max(0.75, MIN_FRAME_LONG_EDGE / longest_edge)
            next_size = tuple(max(1, round(edge * scale)) for edge in image.size)
            if next_size == image.size:
                break
            image = image.resize(next_size, Image.Resampling.LANCZOS)

        raise RemoteAccessError("Khung hình vẫn vượt giới hạn truyền tải sau khi giảm kích thước")

    def _stop(self, session_id: str, reason: str) -> None:
        with self._lock:
            if self._session_id != session_id:
                return
            self._session_id = None
            self._expires_at = 0.0
            self._screen_enabled = False
            self._udp_port = None
            self._udp_key = None
            self._stop_event.set()
        if self.set_tray_session:
            self.set_tray_session(False, "")
        self._send({"kind": "session_closed", "session_id": session_id, "reason": reason})

    def _require_active_session(self, session_id: str) -> None:
        with self._lock:
            active = self._session_id == session_id and self._expires_at > time.monotonic()
        if not active:
            raise RemoteAccessError("Phiên remote access không hoạt động hoặc đã hết hạn")

    def _resolve_path(self, parameter: dict, *, expected: str) -> tuple[Path, Path, str]:
        root_index = parameter.get("root_index")
        relative = parameter.get("path", "")
        if isinstance(root_index, bool) or not isinstance(root_index, int):
            raise RemoteAccessError("Thư mục gốc không hợp lệ")
        if not 0 <= root_index < len(self.file_roots):
            raise RemoteAccessError("Thư mục không nằm trong allowlist")
        if not isinstance(relative, str) or len(relative) > 1024 or "\\" in relative or "\x00" in relative:
            raise RemoteAccessError("Đường dẫn không hợp lệ")
        parts = PurePosixPath(relative).parts
        if any(part in ("..", ".", "/") or ":" in part for part in parts):
            raise RemoteAccessError("Đường dẫn không hợp lệ")

        root = self.file_roots[root_index]
        candidate = root.joinpath(*parts)
        if candidate.is_symlink():
            raise RemoteAccessError("Không cho phép truy cập symbolic link")
        resolved = candidate.resolve(strict=True)
        try:
            if os.path.normcase(os.path.commonpath((str(root), str(resolved)))) != os.path.normcase(str(root)):
                raise RemoteAccessError("Đường dẫn vượt ngoài thư mục được cho phép")
        except ValueError as exc:
            raise RemoteAccessError("Đường dẫn không hợp lệ") from exc
        if expected == "directory" and not resolved.is_dir():
            raise RemoteAccessError("Đường dẫn không phải thư mục")
        if expected == "file" and (not resolved.is_file() or resolved.is_symlink()):
            raise RemoteAccessError("Không tìm thấy tệp được phép")
        return root, resolved, "/".join(parts)

    def _list_directory(self, parameter: dict) -> dict:
        if parameter.get("root_index") is None:
            return {
                "roots": [
                    {"root_index": index, "label": root.name or str(root.drive)}
                    for index, root in enumerate(self.file_roots)
                ],
                "entries": [],
                "path": "",
            }
        root, directory, relative = self._resolve_path(parameter, expected="directory")
        entries = []
        for item in directory.iterdir():
            try:
                if item.is_symlink():
                    continue
                resolved = item.resolve(strict=True)
                if os.path.commonpath((str(root), str(resolved))) != str(root):
                    continue
                is_directory = resolved.is_dir()
                if not is_directory and not resolved.is_file():
                    continue
                entries.append({
                    "name": item.name,
                    "kind": "directory" if is_directory else "file",
                    "size": None if is_directory else resolved.stat().st_size,
                })
            except (OSError, ValueError):
                continue
        entries.sort(key=lambda entry: (entry["kind"] != "directory", entry["name"].casefold()))
        return {"roots": [], "entries": entries[:500], "path": relative}

    def _preview_file(self, parameter: dict) -> dict:
        _, file_path, relative = self._resolve_path(parameter, expected="file")
        if file_path.suffix.lower() not in SAFE_PREVIEW_EXTENSIONS:
            raise RemoteAccessError("Chỉ xem trước được tệp văn bản TXT, MD, CSV, JSON hoặc LOG")
        size = file_path.stat().st_size
        if size > MAX_PREVIEW_BYTES:
            raise RemoteAccessError("Tệp xem trước vượt giới hạn 8 KiB")
        content = file_path.read_bytes().decode("utf-8-sig")
        return {"path": relative, "content": content}

    def _download_file(self, request_id: str, session_id: str, parameter: dict) -> None:
        _, file_path, relative = self._resolve_path(parameter, expected="file")
        size = file_path.stat().st_size
        if size > MAX_DOWNLOAD_BYTES:
            raise RemoteAccessError("Tệp vượt giới hạn tải 5 MiB")
        content = file_path.read_bytes()
        if len(content) > MAX_DOWNLOAD_BYTES:
            raise RemoteAccessError("Tệp thay đổi và vượt giới hạn tải 5 MiB")
        chunks = [
            content[offset:offset + DOWNLOAD_CHUNK_BYTES]
            for offset in range(0, len(content), DOWNLOAD_CHUNK_BYTES)
        ] or [b""]
        self._send({
            "kind": "download_begin",
            "session_id": session_id,
            "request_id": request_id,
            "filename": file_path.name,
            "path": relative,
            "size": len(content),
            "chunk_count": len(chunks),
        })
        for index, chunk in enumerate(chunks):
            self._send({
                "kind": "download_chunk",
                "session_id": session_id,
                "request_id": request_id,
                "chunk_index": index,
                "content": base64.b64encode(chunk).decode("ascii"),
            })
        self._send({
            "kind": "download_end",
            "session_id": session_id,
            "request_id": request_id,
        })

    def _send_response(
        self,
        request_id: str,
        session_id: str,
        ok: bool,
        payload: dict | None = None,
        error: str | None = None,
    ) -> None:
        message = {
            "kind": "response",
            "session_id": session_id,
            "request_id": request_id,
            "ok": ok,
        }
        if payload is not None:
            message["payload"] = payload
        if error is not None:
            message["error"] = error
        self._send(message)

    def _send(self, data: dict) -> None:
        data["client_id"] = self.client_id
        if self.token:
            data["token"] = self.token
        self.client.send_message({"type": "remote_access", "data": data})
