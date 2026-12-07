"""Cầu nối Server Core -> MySQL (TV4).

Gắn vào Server bằng:
    runtime = build_runtime(handler=DbEventHandler(notifier=...))

Mọi hàm on_* chạy trên thread nhận của từng Agent nên phải nhanh và không
ném lỗi ra ngoài. `notifier(event_type, payload)` là nơi WebSocket phát tin
cho React (tùy chọn).
"""

from __future__ import annotations

import logging
from typing import Callable

from backend.database.db_connection import transaction
from backend.repositories.client_repository import ONLINE, ClientRepository
from backend.repositories.command_repository import CommandRepository
from backend.repositories.metrics_repository import MetricsRepository
from backend.repositories.utils import parse_ts, to_iso, utcnow
from backend.server.client_manager import ServerEventHandler

log = logging.getLogger(__name__)
Notifier = Callable[[str, dict], None]


class DbEventHandler(ServerEventHandler):
    def __init__(
        self,
        notifier: Notifier | None = None,
        clients: ClientRepository | None = None,
        metrics: MetricsRepository | None = None,
        commands: CommandRepository | None = None,
        remote_access=None,
    ) -> None:
        self.notifier = notifier
        self.clients = clients or ClientRepository()
        self.metrics = metrics or MetricsRepository()
        self.commands = commands or CommandRepository()
        self.remote_access = remote_access

    # on_client_connected: chưa có hostname nên chưa ghi DB; chờ gói monitor đầu tiên.

    def on_monitor(self, event: dict) -> None:
        data = event["data"]
        received_at = parse_ts(event.get("received_at")) or utcnow()
        with transaction() as cur:  # clients + client_metrics cùng một transaction
            previous = self.clients.get_status(cur, data["client_id"])
            self.clients.upsert_monitor(cur, data, received_at)
            self.metrics.insert(cur, data, received_at)
        if previous != ONLINE:
            self._notify("client_online", {"client_id": data["client_id"],
                                           "hostname": data.get("hostname")})
        self._notify("metric_updated", {
            "client_id": data["client_id"],
            "cpu_usage": data.get("cpu_usage"),
            "ram_usage": data.get("ram_usage"),
            "disk_usage": data.get("disk_usage"),
            "collected_at": data.get("collected_at"),
            "last_seen": to_iso(received_at),
        })

    def on_heartbeat(self, event: dict) -> None:
        client_id = event["data"]["client_id"]
        received_at = parse_ts(event.get("received_at")) or utcnow()
        with transaction() as cur:
            known = self.clients.touch(cur, client_id, received_at)
        if not known:
            log.debug("heartbeat của %s trước khi có monitor; bỏ qua", client_id)

    def on_client_disconnected(self, event: dict) -> None:
        self._set_offline(event)

    def on_client_timeout(self, event: dict) -> None:
        self._set_offline(event)

    def on_command_result(self, event: dict) -> None:
        data = event["data"]
        if self.commands.apply_result(data):
            self._notify("command_result", {
                "client_id": data["client_id"],
                "command_id": data["command_id"],
                "status": data["status"],
            })
        else:
            log.warning("command_result cho lệnh không tồn tại: %s", data.get("command_id"))

    def on_remote_access(self, event: dict) -> None:
        if self.remote_access is None:
            return
        try:
            self.remote_access.handle_agent_event(event)
        except Exception:
            log.exception("xử lý sự kiện remote access thất bại")

    def _set_offline(self, event: dict) -> None:
        client_id = event.get("client_id")
        if not client_id:
            return
        last_seen = parse_ts(event.get("last_seen"))
        with transaction() as cur:
            changed = self.clients.mark_offline(cur, client_id, last_seen)
        if self.remote_access is not None:
            self.remote_access.stop_client(client_id, event.get("reason", "agent_offline"))
        if changed:
            self._notify("client_offline", {"client_id": client_id,
                                            "reason": event.get("reason")})

    def _notify(self, event_type: str, payload: dict) -> None:
        if self.notifier is None:
            return
        try:
            self.notifier(event_type, payload)
        except Exception:
            log.exception("notifier lỗi cho %s", event_type)
