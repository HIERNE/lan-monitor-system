"""MOD-1.6.1 đến MOD-1.6.7:
Module tiếp nhận, phân tích, thực thi lệnh từ Server và gửi phản hồi kết quả (command_result).

Phụ trách: TV2 - Trần Minh Khâm
"""

from __future__ import annotations

import json
import logging
import os
import platform
import subprocess
from typing import Any, Dict, Optional

from backend.agent.tcp_client import TcpClient
from backend.agent.process_control import (
    ProcessControlError,
    list_user_processes,
    terminate_user_process,
    terminate_user_process_group,
)
from backend.models import message as msg_proto

log = logging.getLogger(__name__)
SHUTDOWN_ACTION_DELAY_SECONDS = 20
RESTART_ACTION_DELAY_SECONDS = 20


class CommandHandler:
    """Tiếp nhận và thực thi các lệnh điều khiển từ Server."""

    def __init__(
        self,
        client: TcpClient,
        client_id: str,
        collector: Optional[Any] = None,
        agent_token: str = "",
        remote_access: Optional[Any] = None,
    ) -> None:
        self.client = client
        self.client_id = client_id
        self.collector = collector
        self.agent_token = agent_token
        self.remote_access = remote_access

    def handle_command(self, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """MOD-1.6.1 & MOD-1.6.2: Phân tích thông điệp command và thực thi."""
        data = msg.get("data", {})
        command_id = data.get("command_id")
        command_type = data.get("command_type")
        parameter = data.get("parameter", {})

        if not command_id or not command_type:
            log.warning("Bỏ qua lệnh thiếu command_id hoặc command_type: %s", msg)
            return None

        if command_type == "REMOTE_ACCESS":
            log.info("Nhận lệnh remote access: command_id=%s", command_id)
        else:
            log.info("Nhận được lệnh từ Server: command_id=%s, type=%s, param=%s", command_id, command_type, parameter)

        # MOD-1.6.3: Phân loại và thực thi
        status, result_message, exit_code = self.dispatch_command(command_type, parameter)
        if command_type == "REMOTE_ACCESS":
            return None

        # Tạo gói tin phản hồi command_result
        result_msg = msg_proto.build_command_result(
            command_id=command_id,
            client_id=self.client_id,
            status=status,
            result_message=result_message,
            exit_code=exit_code,
        )
        if self.agent_token:
            result_msg["data"]["token"] = self.agent_token

        # Gửi kết quả về Server
        try:
            packet = msg_proto.encode_message(result_msg)
            self.client.send_raw(packet)
            log.info("Đã gửi phản hồi lệnh %s: status=%s, exit_code=%s", command_id, status, exit_code)
        except Exception as exc:  # noqa: BLE001
            log.error("Không thể gửi phản hồi command_result: %s", exc)

        return result_msg

    def dispatch_command(self, command_type: str, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        """Điều phối thực thi theo loại lệnh."""
        if command_type == msg_proto.CMD_PING_TEST:
            return self._handle_ping_test(parameter)
        elif command_type == "REMOTE_ACCESS" and self.remote_access is not None:
            return self.remote_access.handle_command(parameter)
        elif command_type == msg_proto.CMD_GET_CONFIG:
            return self._handle_get_config(parameter)
        elif command_type == msg_proto.CMD_SHUTDOWN:
            if not self._power_actions_enabled():
                return (
                    msg_proto.STATUS_FAILED,
                    "Agent chưa được chủ máy cho phép điều khiển nguồn từ xa",
                    1,
                )
            return self._handle_shutdown(parameter)
        elif command_type == msg_proto.CMD_RESTART:
            if not self._power_actions_enabled():
                return (
                    msg_proto.STATUS_FAILED,
                    "Agent chưa được chủ máy cho phép điều khiển nguồn từ xa",
                    1,
                )
            return self._handle_restart(parameter)
        elif command_type == msg_proto.CMD_SCREEN:
            return self._handle_screen(parameter)
        elif command_type == msg_proto.CMD_LIST_PROCESSES:
            return self._handle_list_processes(parameter)
        elif command_type == msg_proto.CMD_TERMINATE_PROCESS:
            return self._handle_terminate_process(parameter)
        elif command_type == msg_proto.CMD_TERMINATE_PROCESS_GROUP:
            return self._handle_terminate_process_group(parameter)
        else:
            log.warning("Loại lệnh không hỗ trợ hoặc ngoài allowlist: %s", command_type)
            return (
                msg_proto.STATUS_FAILED,
                f"Lệnh không được hỗ trợ trong phiên bản hiện tại: {command_type}",
                1,
            )

    def _handle_list_processes(self, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        try:
            processes = list_user_processes()
        except ProcessControlError as exc:
            return msg_proto.STATUS_FAILED, str(exc), 1
        return (
            msg_proto.STATUS_SUCCESS,
            json.dumps({"processes": processes}, ensure_ascii=False),
            0,
        )

    def _handle_terminate_process(self, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        try:
            message = terminate_user_process(parameter.get("pid"), parameter.get("process_name"))
        except ProcessControlError as exc:
            return msg_proto.STATUS_FAILED, str(exc), 1
        return msg_proto.STATUS_SUCCESS, message, 0

    def _handle_terminate_process_group(self, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        try:
            message = terminate_user_process_group(
                parameter.get("pids"),
                parameter.get("process_name"),
            )
        except ProcessControlError as exc:
            return msg_proto.STATUS_FAILED, str(exc), 1
        return msg_proto.STATUS_SUCCESS, message, 0

    def _power_actions_enabled(self) -> bool:
        return bool(self.remote_access is not None and self.remote_access.enabled)

    def _handle_ping_test(self, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        """Lệnh PING_TEST: Kiểm tra độ trễ và sự sống của Agent."""
        echo = parameter.get("echo", "pong")
        return (msg_proto.STATUS_SUCCESS, str(echo), 0)

    def _handle_get_config(self, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        """MOD-1.6.7: Trả về thông tin cấu hình phần cứng/hệ điều hành."""
        if self.collector is not None:
            try:
                info = self.collector.collect_monitor_data()
                summary = {
                    "hostname": info.get("hostname"),
                    "ip_address": info.get("ip_address"),
                    "mac_address": info.get("mac_address"),
                    "os_name": info.get("os_name"),
                    "cpu_name": info.get("cpu_name"),
                    "cpu_cores": info.get("cpu_cores"),
                    "ram_total": info.get("ram_total"),
                    "disk_total": info.get("disk_total"),
                }
                return (msg_proto.STATUS_SUCCESS, json.dumps(summary, ensure_ascii=False), 0)
            except Exception as exc:  # noqa: BLE001
                return (msg_proto.STATUS_FAILED, f"Lỗi lấy cấu hình máy: {exc}", 1)
        return (msg_proto.STATUS_SUCCESS, "Cấu hình sẵn sàng (chưa liên kết collector)", 0)

    def _handle_shutdown(self, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        return self._schedule_power_action(restart=False)

    def _handle_restart(self, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        return self._schedule_power_action(restart=True)

    @staticmethod
    def _schedule_power_action(*, restart: bool) -> tuple[str, str, int]:
        action = "khởi động lại" if restart else "tắt máy"
        delay_seconds = RESTART_ACTION_DELAY_SECONDS if restart else SHUTDOWN_ACTION_DELAY_SECONDS
        system = platform.system()
        if system == "Darwin":
            verb = "restart" if restart else "shut down"
            try:
                subprocess.run(
                    ["/usr/bin/osascript", "-e", f'tell application "System Events" to {verb}'],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                log.warning("macOS từ chối lệnh %s từ xa: %s", action, exc)
                return (
                    msg_proto.STATUS_FAILED,
                    "macOS từ chối lệnh nguồn; chủ máy cần cấp quyền Automation cho Agent "
                    "điều khiển System Events tại Cài đặt hệ thống > Quyền riêng tư & Bảo mật > Tự động hóa",
                    1,
                )
            return (
                msg_proto.STATUS_SUCCESS,
                f"Đã gửi yêu cầu {action} tới macOS; thao tác có thể cần quyền xác nhận tại máy",
                0,
            )

        if system != "Windows":
            return (
                msg_proto.STATUS_FAILED,
                f"Lệnh {action} từ xa hiện chỉ hỗ trợ Windows và macOS",
                1,
            )

        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        shutdown_exe = os.path.join(system_root, "System32", "shutdown.exe")
        action_flag = "/r" if restart else "/s"
        cancel_message = (
            f"LAN Monitor: {action} đã được Admin lên lịch sau "
            f"{delay_seconds} giây. Hủy tại máy bằng lệnh shutdown /a."
        )
        try:
            subprocess.run(
                [
                    shutdown_exe,
                    action_flag,
                    "/t",
                    str(delay_seconds),
                    "/c",
                    cancel_message,
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("Không thể lên lịch %s từ xa: %s", action, exc)
            return (
                msg_proto.STATUS_FAILED,
                f"Không thể lên lịch {action}; kiểm tra quyền của Agent",
                1,
            )

        return (
            msg_proto.STATUS_SUCCESS,
            f"Đã lên lịch {action} sau {delay_seconds} giây; "
            "người tại máy có thể hủy bằng lệnh shutdown /a",
            0,
        )

    def _handle_screen(self, parameter: Dict[str, Any]) -> tuple[str, str, int]:
        """MOD-1.6.6: Lệnh Screen (mô phỏng/thông báo bảo mật)."""
        log.info("Nhận lệnh SCREEN.")
        return (
            msg_proto.STATUS_SUCCESS,
            "Mô phỏng: Chụp ảnh màn hình đã được xử lý (Demo mode)",
            0,
        )
