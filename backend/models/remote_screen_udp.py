"""Wire format for authenticated, chunked UDP screen frames."""

from __future__ import annotations

import struct
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"NWS1"
HEADER = struct.Struct("!4s16sIHHI")
AUTH_TAG_BYTES = 16
MAX_DATAGRAM_BYTES = 1200
CHUNK_BYTES = MAX_DATAGRAM_BYTES - HEADER.size - AUTH_TAG_BYTES
MAX_FRAME_BYTES = 1_500_000
MAX_FRAME_CHUNKS = (MAX_FRAME_BYTES + CHUNK_BYTES - 1) // CHUNK_BYTES


def build_frame_packets(
    session_id: str,
    sequence: int,
    frame: bytes,
    key: bytes,
) -> list[bytes]:
    if not 1 <= sequence <= 0xFFFFFFFF:
        raise ValueError("Số thứ tự frame không hợp lệ")
    if len(key) != 32:
        raise ValueError("Khóa UDP phải có 32 byte")
    if not frame or len(frame) > MAX_FRAME_BYTES:
        raise ValueError("Kích thước frame UDP không hợp lệ")
    session_bytes = uuid.UUID(session_id).bytes
    count = (len(frame) + CHUNK_BYTES - 1) // CHUNK_BYTES
    cipher = AESGCM(key)
    packets = []
    for index in range(count):
        payload = frame[index * CHUNK_BYTES:(index + 1) * CHUNK_BYTES]
        header = HEADER.pack(MAGIC, session_bytes, sequence, index, count, len(frame))
        nonce = b"\x00" * 6 + struct.pack("!IH", sequence, index)
        packets.append(header + cipher.encrypt(nonce, payload, header))
    return packets
