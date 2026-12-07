"""WebSocket phát sự kiện thời gian thực cho React (TV4).

DbEventHandler chạy trên thread của Agent, còn FastAPI chạy trên event loop,
nên notify_threadsafe() chuyển việc sang loop bằng run_coroutine_threadsafe.

Tin gửi cho client: {"type": "metric_updated" | "client_online" | "client_offline"
                          | "command_result", "data": {...}}
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import WebSocket

log = logging.getLogger(__name__)


class WebSocketManager:
    def __init__(self) -> None:
        self._sockets: set[WebSocket] = set()
        self._user_ids: dict[WebSocket, int] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket, user_id: int) -> None:
        await ws.accept()
        self._sockets.add(ws)
        self._user_ids[ws] = user_id

    def disconnect(self, ws: WebSocket) -> None:
        self._sockets.discard(ws)
        self._user_ids.pop(ws, None)

    @property
    def count(self) -> int:
        return len(self._sockets)

    async def broadcast(self, event_type: str, payload: dict) -> None:
        message = {"type": event_type, "data": payload}
        for ws in list(self._sockets):
            try:
                await ws.send_json(message)
            except Exception:  # client đã đóng
                self.disconnect(ws)

    async def send_to_user(self, user_id: int, event_type: str, payload: dict) -> None:
        message = {"type": event_type, "data": payload}
        for ws in list(self._sockets):
            if self._user_ids.get(ws) != user_id:
                continue
            try:
                await ws.send_json(message)
            except Exception:
                self.disconnect(ws)

    def notify_threadsafe(self, event_type: str, payload: dict) -> None:
        """Gọi từ thread bất kỳ; không chờ kết quả, không ném lỗi."""
        loop = self._loop
        if loop is None or loop.is_closed() or not self._sockets:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(event_type, payload), loop)
        except RuntimeError:
            log.debug("event loop đã đóng; bỏ qua %s", event_type)

    def notify_user_threadsafe(self, user_id: int, event_type: str, payload: dict) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(self.send_to_user(user_id, event_type, payload), loop)
        except RuntimeError:
            log.debug("event loop đã đóng; bỏ qua %s", event_type)
