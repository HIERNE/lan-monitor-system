"""MOD-1.1.1: Điểm khởi chạy chính của Client Agent.
Tích hợp:
  - TV1: SystemInfoCollector (thu thập thông tin hệ thống và đóng gói gói tin monitor)
  - TV2: TcpClient, HeartbeatWorker, CommandHandler, TrayApp
  - TV3: Kết nối tới TCP Server, duy trì định dạng chuẩn JSON newline-delimited

Phụ trách: TV2 - Trần Minh Khâm
"""

from __future__ import annotations

import argparse
import ctypes
import logging
import os
import signal
import ssl
import sys
import threading
import time
from typing import Optional

# Tải cấu hình từ .env nếu có
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from backend.agent.command_handler import CommandHandler
from backend.agent.heartbeat import HeartbeatWorker
from backend.agent.remote_access import AgentRemoteAccess
from backend.agent.system_info import SystemInfoCollector, get_hostname
from backend.agent.tcp_client import TcpClient
from backend.agent.tray_app import TrayApp
from backend.logging_config import configure_logging

log = logging.getLogger("backend.agent")


def enable_windows_dpi_awareness() -> None:
    """Bật Per-Monitor DPI awareness trên Windows để ImageGrab chụp đúng độ phân giải thật."""
    if sys.platform != "win32":
        return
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


class AgentApp:
    """Ứng dụng Client Agent hoàn chỉnh."""

    def __init__(
        self,
        server_host: str = "127.0.0.1",
        server_port: int = 9000,
        monitor_interval: float = 5.0,
        heartbeat_interval: float = 5.0,
        reconnect_interval: float = 5.0,
        agent_token: str = "",
        enable_tray: bool = True,
        ssl_context: ssl.SSLContext | None = None,
        remote_access_enabled: bool = False,
        remote_access_consented: bool = False,
        file_roots: list[str] | None = None,
    ) -> None:
        self.server_host = server_host
        self.server_port = server_port
        self.monitor_interval = max(1.0, float(monitor_interval))
        self.heartbeat_interval = max(1.0, float(heartbeat_interval))
        self.reconnect_interval = max(1.0, float(reconnect_interval))
        self.agent_token = agent_token
        self.enable_tray = enable_tray

        self._stop_event = threading.Event()
        self._monitor_thread: Optional[threading.Thread] = None

        log.info("Khởi tạo SystemInfoCollector (TV1)...")
        self.collector = SystemInfoCollector(
            server_host=self.server_host,
            agent_token=self.agent_token,
        )
        self.client_id = self.collector.client_id
        self.hostname = get_hostname()

        log.info("Agent Client ID: %s | Hostname: %s", self.client_id, self.hostname)

        # Khởi tạo TCP Client
        self.tcp_client = TcpClient(
            host=self.server_host,
            port=self.server_port,
            timeout=5.0,
            reconnect_interval=self.reconnect_interval,
            ssl_context=ssl_context,
        )

        # Khởi tạo bộ gửi Heartbeat
        self.heartbeat_worker = HeartbeatWorker(
            client=self.tcp_client,
            client_id=self.client_id,
            interval_sec=self.heartbeat_interval,
            agent_token=self.agent_token,
        )

        # Khởi tạo UI (mặc định mở cửa sổ ClientAgentWindow; --tray-only dùng System Tray)
        server_addr = f"{self.server_host}:{self.server_port}"
        from backend.agent.autostart import is_autostart_enabled, toggle_autostart

        def _reconnect_to(host: str, port: int) -> None:
            self.server_host = host
            self.server_port = int(port)
            self.tcp_client.host = host
            self.tcp_client.port = int(port)
            self.tcp_client.connect()

        if getattr(self, "tray_only", False):
            self.tray = TrayApp(
                client_id=self.client_id,
                hostname=self.hostname,
                server_address=server_addr,
                is_connected_fn=lambda: self.tcp_client.is_connected,
                on_reconnect_fn=self.tcp_client.connect,
                on_exit_fn=self.stop,
                collector=self.collector,
            )
            self.tray.set_autostart_callbacks(is_autostart_enabled, toggle_autostart)
        else:
            from backend.agent.agent_window import ClientAgentWindow

            self.tray = ClientAgentWindow(
                client_id=self.client_id,
                hostname=self.hostname,
                server_host=self.server_host,
                server_port=self.server_port,
                is_connected_fn=lambda: self.tcp_client.is_connected,
                on_reconnect_fn=_reconnect_to,
                on_exit_fn=self.stop,
                is_autostart_fn=is_autostart_enabled,
                on_toggle_autostart_fn=toggle_autostart,
                collector=self.collector,
            )

        self.tcp_client.set_on_status_callback(self._on_tcp_status)
        self.remote_access = AgentRemoteAccess(
            self.tcp_client,
            self.client_id,
            self.agent_token,
            enabled=remote_access_enabled,
            consented=remote_access_consented,
            file_roots=file_roots or [],
            set_tray_session=self.tray.set_remote_session,
        )
        if hasattr(self.tray, "set_remote_stop_callback"):
            self.tray.set_remote_stop_callback(self.remote_access.stop_local)
        self.command_handler = CommandHandler(
            client=self.tcp_client,
            client_id=self.client_id,
            collector=self.collector,
            agent_token=self.agent_token,
            remote_access=self.remote_access,
        )
        self.tcp_client.set_on_command_callback(self.command_handler.handle_command)

    def _on_tcp_status(self, connected: bool, message: str) -> None:
        self.tray.update_status(connected, message)
        if not connected:
            self.remote_access.stop_local()

    def start(self) -> None:
        """Bắt đầu chạy Agent."""
        log.info("Bắt đầu khởi động các dịch vụ Agent...")
        self._stop_event.clear()

        # Thử kết nối lần đầu
        self.tcp_client.connect()

        # Bắt đầu worker nhận dữ liệu và tự động reconnect sau lần thử đầu tiên
        self.tcp_client.start_background_workers()

        # Bắt đầu Heartbeat
        self.heartbeat_worker.start()

        # Bắt đầu gửi dữ liệu monitor định kỳ
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop,
            name="Agent-MonitorSender",
            daemon=True,
        )
        self._monitor_thread.start()

        # Khởi động Tray UI trên Main Thread
        if self.enable_tray:
            self.tray.run()
        else:
            log.info("Agent đang chạy ở chế độ Console (CLI) không có Tray.")
            try:
                while not self._stop_event.is_set():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                log.info("Nhận tín hiệu dừng từ bàn phím (Ctrl+C).")
                self.stop()

    def _monitor_loop(self) -> None:
        """Luồng gửi gói tin monitor định kỳ."""
        # Chờ 1 giây đầu tiên để các bộ đếm CPU sẵn sàng
        time.sleep(1.0)
        while not self._stop_event.is_set():
            if self.tcp_client.is_connected:
                try:
                    packet = self.collector.monitor_packet()
                    success = self.tcp_client.send_raw(packet)
                    if success:
                        log.debug("Đã gửi thành công gói tin monitor (%d bytes)", len(packet))
                except Exception as exc:  # noqa: BLE001
                    log.error("Lỗi khi thu thập hoặc gửi monitor: %s", exc)

            # Chờ đúng chu kỳ monitor
            if self._stop_event.wait(timeout=self.monitor_interval):
                break

    def stop(self) -> None:
        """MOD-1.2.5: Dừng toàn bộ Agent và giải phóng tài nguyên."""
        if self._stop_event.is_set():
            return
        log.info("Đang dừng ứng dụng Agent...")
        self._stop_event.set()

        # Dừng heartbeat
        self.heartbeat_worker.stop()

        self.remote_access.stop_all()

        # Dừng TCP Client
        self.tcp_client.stop()

        # Dừng luồng monitor
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=2.0)

        log.info("Ứng dụng Agent đã dừng hoàn toàn.")


def main() -> None:
    enable_windows_dpi_awareness()
    parser = argparse.ArgumentParser(description="LAN Monitor System - Client Agent")
    parser.add_argument(
        "--server-host",
        default=os.getenv("SERVER_HOST", "127.0.0.1"),
        help="Địa chỉ IP của TCP Server (mặc định: 127.0.0.1 hoặc lấy từ SERVER_HOST)",
    )
    parser.add_argument(
        "--server-port",
        type=int,
        default=int(os.getenv("SERVER_PORT", "9000")),
        help="Cổng TCP Server (mặc định: 9000)",
    )
    parser.add_argument(
        "--monitor-interval",
        type=float,
        default=float(os.getenv("MONITOR_INTERVAL_SEC", "5.0")),
        help="Chu kỳ gửi monitor tính bằng giây (mặc định: 5.0)",
    )
    parser.add_argument(
        "--heartbeat-interval",
        type=float,
        default=float(os.getenv("HEARTBEAT_INTERVAL_SEC", "5.0")),
        help="Chu kỳ gửi heartbeat tính bằng giây (mặc định: 5.0)",
    )
    parser.add_argument(
        "--reconnect-interval",
        type=float,
        default=float(os.getenv("RECONNECT_INTERVAL_SEC", "5.0")),
        help="Khoảng thời gian chờ kết nối lại (mặc định: 5.0)",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("AGENT_TOKEN", ""),
        help="Mã token xác thực nếu Server yêu cầu",
    )
    parser.add_argument(
        "--server-ca-file",
        default=os.getenv("SERVER_CA_FILE", ""),
        help="CA/certificate dùng để xác thực TLS của Server",
    )
    parser.add_argument(
        "--remote-access",
        action="store_true",
        default=os.getenv("AGENT_REMOTE_ACCESS_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"},
        help="Cho phép Admin mở phiên màn hình/file sau khi chủ máy xác nhận",
    )
    parser.add_argument(
        "--file-root",
        action="append",
        default=None,
        help="Thư mục được phép duyệt/tải (có thể lặp lại; mặc định lấy AGENT_FILE_ROOTS)",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Chạy ngầm không mở biểu tượng System Tray (Console Mode)",
    )
    parser.add_argument(
        "--no-autostart",
        action="store_true",
        help="Không tự đăng ký khởi động cùng hệ điều hành",
    )
    parser.add_argument(
        "--log-level",
        default=os.getenv("LOG_LEVEL", "INFO"),
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Mức ghi log (mặc định: INFO)",
    )
    args = parser.parse_args()

    ssl_context = None
    if args.server_ca_file:
        ssl_context = ssl.create_default_context(cafile=args.server_ca_file)
    if args.remote_access and (ssl_context is None or not args.token):
        parser.error("Remote access cần --server-ca-file và --token để mã hóa, xác thực kết nối")
    file_roots = args.file_root
    if file_roots is None:
        configured_roots = os.getenv("AGENT_FILE_ROOTS", "")
        file_roots = [value.strip() for value in configured_roots.split(os.pathsep) if value.strip()]
    if args.remote_access:
        remote_access_consented = _confirm_remote_access(file_roots)
    else:
        remote_access_consented = False

    configure_logging("agent", args.log_level)

    if not args.no_autostart:
        from backend.agent.autostart import ensure_autostart_default

        ensure_autostart_default()

    agent = AgentApp(
        server_host=args.server_host,
        server_port=args.server_port,
        monitor_interval=args.monitor_interval,
        heartbeat_interval=args.heartbeat_interval,
        reconnect_interval=args.reconnect_interval,
        agent_token=args.token,
        enable_tray=not args.no_tray,
        ssl_context=ssl_context,
        remote_access_enabled=args.remote_access,
        remote_access_consented=remote_access_consented,
        file_roots=file_roots,
    )

    # Đăng ký signal handler để dừng an toàn trên Unix/Windows
    def _sig_handler(sig, frame):
        log.info("Nhận tín hiệu kết thúc hệ thống (%s)...", sig)
        agent.stop()
        sys.exit(0)

    try:
        signal.signal(signal.SIGINT, _sig_handler)
        signal.signal(signal.SIGTERM, _sig_handler)
    except Exception:
        pass

    agent.start()


def _confirm_remote_access(file_roots: list[str]) -> bool:
    scope = "\n".join(file_roots) if file_roots else "(không cho phép duyệt/tải file)"
    prompt = (
        "Cho phép Admin đã xác thực mở phiên xem màn hình chỉ đọc trên máy này "
        "mà không cần hỏi lại từng phiên?\n\n"
        f"Thư mục file được phép:\n{scope}\n\n"
        "Agent sẽ hiển thị trạng thái phiên đang hoạt động. Bạn có thể dừng phiên "
        "từ biểu tượng khay hệ thống."
    )
    if sys.platform == "win32":
        answer = ctypes.windll.user32.MessageBoxW(
            0,
            prompt,
            "LAN Monitor - Xác nhận quản lý từ xa",
            0x4 | 0x30,
        )
        return answer == 6
    try:
        return input(f"{prompt}\nNhập YES để đồng ý: ").strip() == "YES"
    except EOFError:
        return False


if __name__ == "__main__":
    main()
