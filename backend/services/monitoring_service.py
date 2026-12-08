"""Cầu nối Server Core -> MySQL (TV4).

Gắn vào Server bằng:
    runtime = build_runtime(handler=DbEventHandler(notifier=...))

Mọi hàm on_* chạy trên thread nhận của từng Agent nên phải nhanh và không
ném lỗi ra ngoài. `notifier(event_type, payload)` là nơi WebSocket phát tin
cho React (tùy chọn).
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from backend.database.db_connection import transaction
from backend.repositories.client_repository import ONLINE, ClientRepository
from backend.repositories.command_repository import CommandRepository
from backend.repositories.metrics_repository import MetricsRepository
from backend.repositories.utils import parse_ts, to_float, to_int, to_iso, utcnow
from backend.server.client_manager import ServerEventHandler

log = logging.getLogger(__name__)
Notifier = Callable[[str, dict], None]
_metrics_file_logger = logging.getLogger("lan_monitor.metrics")
_metrics_file_logger.setLevel(logging.INFO)
_metrics_file_logger.propagate = False
_metrics_file_handler_lock = threading.Lock()
_metrics_file_handler: RotatingFileHandler | None = None


def _format_metrics_line(data: dict) -> str:
    def gb(value: object) -> str:
        number = to_int(value)
        return f"{number / 1_000_000_000:.2f}" if number is not None else "N/A"

    ram_used = to_int(data.get("ram_used"))
    ram_total = to_int(data.get("ram_total"))
    ram_percent = to_float(data.get("ram_usage"))
    if ram_percent is None and ram_used is not None and ram_total:
        ram_percent = ram_used * 100 / ram_total

    disk_free = to_int(data.get("disk_free"))
    disk_total = to_int(data.get("disk_total"))
    disk_percent = (
        disk_free * 100 / disk_total
        if disk_free is not None and disk_total
        else None
    )
    if disk_percent is None:
        disk_usage = to_float(data.get("disk_usage"))
        if disk_usage is not None:
            disk_percent = 100 - disk_usage

    cpu_percent = to_float(data.get("cpu_usage"))
    uptime = to_int(data.get("uptime_seconds"))
    return (
        f"client_id={data.get('client_id')!r} "
        f"cpu={f'{cpu_percent:.2f}' if cpu_percent is not None else 'N/A'}% "
        f"ram={gb(data.get('ram_used'))}/{gb(data.get('ram_total'))} GB "
        f"({f'{ram_percent:.2f}' if ram_percent is not None else 'N/A'}%) "
        f"disk_free={gb(data.get('disk_free'))} GB "
        f"({f'{disk_percent:.2f}' if disk_percent is not None else 'N/A'}% free) "
        f"uptime={f'{uptime}s' if uptime is not None else 'N/A'}"
    )


def _write_metrics_file(data: dict) -> None:
    global _metrics_file_handler
    if _metrics_file_handler is None:
        with _metrics_file_handler_lock:
            if _metrics_file_handler is None:
                metrics_path = (
                    Path(__file__).resolve().parents[2] / "logs" / "metrics.txt"
                )
                metrics_path.parent.mkdir(parents=True, exist_ok=True)
                handler = RotatingFileHandler(
                    metrics_path,
                    maxBytes=5 * 1024 * 1024,
                    backupCount=5,
                    encoding="utf-8",
                )
                handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
                _metrics_file_logger.addHandler(handler)
                _metrics_file_handler = handler
    _metrics_file_logger.info("%s", _format_metrics_line(data))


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
        self.metrics_db_interval_sec = int(
            os.environ.get("METRICS_DB_INTERVAL_SEC", "60")
        )
        if self.metrics_db_interval_sec < 0:
            raise ValueError("METRICS_DB_INTERVAL_SEC không được âm")
        self._last_metrics_db_write: dict[str, datetime] = {}
        self._metrics_locks: dict[str, threading.Lock] = {}
        self._metrics_locks_guard = threading.Lock()
        self.remote_access = remote_access

    # on_client_connected: chưa có hostname nên chưa ghi DB; chờ gói monitor đầu tiên.

    def on_monitor(self, event: dict) -> None:
        data = event["data"]
        received_at = parse_ts(event.get("received_at")) or utcnow()
        try:
            _write_metrics_file(data)
        except OSError:
            log.exception("không thể ghi logs/metrics.txt")

        client_id = data["client_id"]
        with self._metrics_lock_for(client_id):
            last_write = self._last_metrics_db_write.get(client_id)
            write_metric = self.metrics_db_interval_sec > 0 and (
                last_write is None
                or received_at - last_write
                >= timedelta(seconds=self.metrics_db_interval_sec)
            )
            with transaction() as cur:
                previous = self.clients.get_status(cur, client_id)
                self.clients.upsert_monitor(cur, data, received_at)
                if write_metric:
                    self.metrics.insert(cur, data, received_at)
            if write_metric:
                self._last_metrics_db_write[client_id] = received_at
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

    def _metrics_lock_for(self, client_id: str) -> threading.Lock:
        with self._metrics_locks_guard:
            return self._metrics_locks.setdefault(client_id, threading.Lock())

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
