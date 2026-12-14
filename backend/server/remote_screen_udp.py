"""Authenticated, bounded UDP transport for live screen frames."""

from __future__ import annotations

import logging
import socket
import struct
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.models.remote_screen_udp import (
    AUTH_TAG_BYTES,
    CHUNK_BYTES,
    HEADER,
    MAGIC,
    MAX_DATAGRAM_BYTES,
    MAX_FRAME_BYTES,
    MAX_FRAME_CHUNKS,
)

log = logging.getLogger(__name__)

ASSEMBLY_TIMEOUT_SECONDS = 2.0


@dataclass
class _UdpSession:
    client_id: str
    peer_ip: str
    key: bytes
    expires_at: float
    last_frame_sequence: int = 0
    assembly_sequence: int | None = None
    total_size: int = 0
    chunk_count: int = 0
    chunks: dict[int, bytes] = field(default_factory=dict)
    assembly_started_at: float = 0.0


class RemoteScreenUdpServer:
    def __init__(
        self,
        on_frame: Callable[[str, str, bytes], None],
        host: str = "0.0.0.0",
        port: int = 9002,
    ) -> None:
        self.host = host
        self.port = port
        self.on_frame = on_frame
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._sessions: dict[str, _UdpSession] = {}

    def start_background(self) -> None:
        if self._socket is not None:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        except OSError:
            pass
        try:
            sock.bind((self.host, self.port))
        except OSError:
            sock.close()
            raise
        sock.settimeout(0.5)
        self.port = sock.getsockname()[1]
        self._socket = sock
        self._thread = threading.Thread(
            target=self._receive_loop,
            name="remote-screen-udp",
            daemon=True,
        )
        self._thread.start()
        log.info("Remote screen UDP lắng nghe %s:%s", self.host, self.port)

    def stop(self) -> None:
        self._stop.set()
        sock = self._socket
        self._socket = None
        if sock is not None:
            sock.close()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        with self._lock:
            self._sessions.clear()

    def register_session(
        self,
        session_id: str,
        client_id: str,
        peer_ip: str,
        key: bytes,
        expires_at: float,
    ) -> None:
        if len(key) < 32:
            raise ValueError("Khóa UDP của phiên phải có ít nhất 32 byte")
        with self._lock:
            self._sessions[session_id] = _UdpSession(
                client_id=client_id,
                peer_ip=peer_ip,
                key=key,
                expires_at=expires_at,
            )

    def unregister_session(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def _receive_loop(self) -> None:
        sock = self._socket
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                packet, address = sock.recvfrom(MAX_DATAGRAM_BYTES + 1)
            except socket.timeout:
                continue
            except OSError:
                if not self._stop.is_set():
                    log.exception("Lỗi nhận remote screen UDP")
                break
            if len(packet) > MAX_DATAGRAM_BYTES:
                continue
            try:
                complete = self._accept_packet(packet, address[0])
                if complete is not None:
                    session_id, client_id, frame = complete
                    self.on_frame(session_id, client_id, frame)
            except (ValueError, struct.error):
                log.debug("Bỏ gói UDP remote screen không hợp lệ từ %s", address[0])
            except Exception:
                log.exception("Lỗi xử lý frame UDP remote screen")

    def _accept_packet(
        self,
        packet: bytes,
        peer_ip: str,
    ) -> tuple[str, str, bytes] | None:
        minimum = HEADER.size + AUTH_TAG_BYTES + 1
        if len(packet) < minimum:
            return None

        header = packet[:HEADER.size]
        magic, session_bytes, sequence, index, count, total_size = HEADER.unpack(header)
        if magic != MAGIC or sequence == 0:
            return None
        try:
            session_id = str(uuid.UUID(bytes=session_bytes))
        except ValueError:
            return None

        encrypted_payload = packet[HEADER.size:]
        now = time.monotonic()
        with self._lock:
            session = self._sessions.get(session_id)
            if (
                session is None
                or session.expires_at <= now
                or session.peer_ip != peer_ip
            ):
                return None
            if (
                total_size < 1
                or total_size > MAX_FRAME_BYTES
                or count != (total_size + CHUNK_BYTES - 1) // CHUNK_BYTES
                or count > MAX_FRAME_CHUNKS
                or index >= count
            ):
                return None
            expected_chunk_size = (
                CHUNK_BYTES
                if index < count - 1
                else total_size - CHUNK_BYTES * (count - 1)
            )
            if (
                len(encrypted_payload) != expected_chunk_size + AUTH_TAG_BYTES
                or sequence <= session.last_frame_sequence
            ):
                return None
            nonce = b"\x00" * 6 + struct.pack("!IH", sequence, index)
            try:
                payload = AESGCM(session.key).decrypt(nonce, encrypted_payload, header)
            except InvalidTag:
                return None

            if (
                session.assembly_sequence != sequence
                or session.assembly_started_at + ASSEMBLY_TIMEOUT_SECONDS <= now
            ):
                if session.assembly_sequence is not None and sequence < session.assembly_sequence:
                    return None
                session.assembly_sequence = sequence
                session.total_size = total_size
                session.chunk_count = count
                session.chunks.clear()
                session.assembly_started_at = now
            if session.total_size != total_size or session.chunk_count != count:
                return None
            session.chunks.setdefault(index, payload)
            if len(session.chunks) != count:
                return None

            frame = b"".join(session.chunks[chunk_index] for chunk_index in range(count))
            if len(frame) != total_size:
                session.chunks.clear()
                session.assembly_sequence = None
                return None
            session.last_frame_sequence = sequence
            session.chunks.clear()
            session.assembly_sequence = None
            return session_id, session.client_id, frame
