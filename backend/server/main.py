"""Điểm chạy Server Core.

    python -m backend.server.main

TV4 gắn lưu MySQL bằng runtime.clients.set_event_handler(...)
và gửi lệnh bằng runtime.commands.send_command(...).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from backend.logging_config import configure_logging
from backend.server.client_manager import ClientManager, ServerEventHandler
from backend.server.command_manager import CommandManager
from backend.server.connection_manager import ConnectionManager
from backend.server.tcp_server import ServerConfig, TcpServer

log = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class ServerRuntime:
    config: ServerConfig
    connections: ConnectionManager
    clients: ClientManager
    commands: CommandManager
    server: TcpServer


def build_runtime(
    config: ServerConfig | None = None,
    handler: ServerEventHandler | None = None,
) -> ServerRuntime:
    selected = config or ServerConfig.from_env()
    connections = ConnectionManager(selected.max_clients)
    clients = ClientManager(
        connections,
        heartbeat_timeout_sec=selected.heartbeat_timeout_sec,
        handler=handler,
    )
    commands = CommandManager(connections)
    server = TcpServer(selected, connections, clients, commands)
    return ServerRuntime(selected, connections, clients, commands, server)


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    import mysql.connector

    from backend.repositories.client_repository import ClientRepository
    from backend.server.admin_tcp_server import AdminTcpServer
    from backend.server.remote_screen_udp import RemoteScreenUdpServer
    from backend.server.tcp_server import create_tls_context
    from backend.services.monitoring_service import DbEventHandler
    from backend.services.remote_access import RemoteAccessManager

    load_env_file(PROJECT_ROOT / ".env")
    configure_logging("server", os.environ.get("LOG_LEVEL", "INFO"))

    admin_tls_context = create_tls_context(
        os.environ.get("TCP_TLS_CERTFILE", "").strip(),
        os.environ.get("TCP_TLS_KEYFILE", "").strip(),
        required=True,
    )

    try:
        count = ClientRepository().mark_all_offline()
        log.info("đặt %s máy về Offline khi khởi động", count)
    except mysql.connector.Error as exc:
        log.error("MySQL chưa sẵn sàng khi khởi động: %s", exc)

    admin_server_ref: list[AdminTcpServer] = []
    remote_access_ref: list[RemoteAccessManager] = []

    def _notify_all(event_type: str, payload: dict) -> None:
        if admin_server_ref:
            admin_server_ref[0].push_event({"type": event_type, "data": payload})

    def _notify_user(user_id: int, event_type: str, payload: dict) -> None:
        if admin_server_ref:
            admin_server_ref[0].push_user_event(
                user_id,
                {"type": event_type, "data": payload},
            )

    def _notify_udp_frame(session_id: str, client_id: str, frame: bytes) -> None:
        if remote_access_ref:
            remote_access_ref[0].handle_udp_frame(session_id, client_id, frame)

    udp_host = os.environ.get("REMOTE_SCREEN_UDP_HOST", "0.0.0.0").strip() or "0.0.0.0"
    udp_port = int(os.environ.get("REMOTE_SCREEN_UDP_PORT", "9002"))
    udp_server = RemoteScreenUdpServer(_notify_udp_frame, host=udp_host, port=udp_port)
    udp_server.start_background()
    remote_access = RemoteAccessManager(udp_server=udp_server, udp_port=udp_server.port)
    remote_access_ref.append(remote_access)
    runtime = build_runtime(
        handler=DbEventHandler(
            notifier=_notify_all,
            remote_access=remote_access,
        )
    )
    remote_access.bind(runtime.connections, _notify_user)
    remote_access.start_expiry_worker()

    admin_server = AdminTcpServer(
        runtime=runtime,
        remote_access=remote_access,
        ssl_context=admin_tls_context,
    )
    admin_server_ref.append(admin_server)
    admin_server.start_background()

    log.info(
        "Server Core lắng nghe Agent TCP %s:%s | Admin TCP :%s | Screen UDP :%s (tối đa %s Agent)",
        runtime.config.host,
        runtime.config.port,
        admin_server.port,
        udp_server.port,
        runtime.config.max_clients,
    )
    try:
        runtime.server.serve_forever()
    except KeyboardInterrupt:
        log.info("nhận tín hiệu dừng")
    finally:
        remote_access.stop()
        admin_server.stop()
        runtime.server.stop()
        udp_server.stop()


if __name__ == "__main__":
    main()
