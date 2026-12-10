"""Unit tests cho CommandHandler (TV2 - Trần Minh Khâm).
Kiểm tra xử lý các loại lệnh PING_TEST, GET_CONFIG, SHUTDOWN, RESTART, SCREEN và lệnh không hỗ trợ.
"""

import json
import subprocess
import unittest
from unittest.mock import MagicMock, patch

from backend.agent.command_handler import CommandHandler
from backend.models import message as msg_proto
from backend.server.command_manager import validate_command_parameter


class DummyCollector:
    def collect_monitor_data(self):
        return {
            "client_id": "test-client-123",
            "hostname": "TEST-PC",
            "ip_address": "192.168.1.50",
            "mac_address": "AA:BB:CC:DD:EE:FF",
            "os_name": "Windows 11",
            "cpu_name": "Intel Core i7",
            "cpu_cores": 8,
            "ram_total": 16000000000,
            "disk_total": 512000000000,
        }


class CommandHandlerTests(unittest.TestCase):
    def setUp(self):
        self.mock_client = MagicMock()
        self.client_id = "test-client-123"
        self.collector = DummyCollector()
        self.handler = CommandHandler(
            client=self.mock_client,
            client_id=self.client_id,
            collector=self.collector,
        )

    def test_handle_ping_test(self):
        cmd = {
            "type": "command",
            "data": {
                "command_id": "cmd-001",
                "command_type": "PING_TEST",
                "parameter": {"echo": "hello"},
            },
        }
        res = self.handler.handle_command(cmd)
        self.assertIsNotNone(res)
        self.assertEqual(res["type"], msg_proto.MSG_COMMAND_RESULT)
        self.assertEqual(res["data"]["command_id"], "cmd-001")
        self.assertEqual(res["data"]["status"], msg_proto.STATUS_SUCCESS)
        self.assertEqual(res["data"]["result_message"], "hello")
        self.assertEqual(res["data"]["exit_code"], 0)
        self.mock_client.send_raw.assert_called_once()

    def test_command_result_includes_configured_agent_token(self):
        handler = CommandHandler(
            client=self.mock_client,
            client_id=self.client_id,
            collector=self.collector,
            agent_token="test-agent-token",
        )
        result = handler.handle_command({
            "type": "command",
            "data": {"command_id": "cmd-auth", "command_type": "PING_TEST"},
        })
        self.assertEqual(result["data"]["token"], "test-agent-token")

    def test_remote_access_uses_its_own_response_protocol(self):
        remote_access = MagicMock()
        remote_access.handle_command.return_value = ("SUCCESS", "started", 0)
        handler = CommandHandler(
            client=self.mock_client,
            client_id=self.client_id,
            remote_access=remote_access,
        )

        result = handler.handle_command({
            "type": "command",
            "data": {
                "command_id": "ra-request",
                "command_type": "REMOTE_ACCESS",
                "parameter": {"action": "start"},
            },
        })

        self.assertIsNone(result)
        remote_access.handle_command.assert_called_once_with({"action": "start"})
        self.mock_client.send_raw.assert_not_called()

    def test_handle_get_config(self):
        cmd = {
            "type": "command",
            "data": {
                "command_id": "cmd-002",
                "command_type": "GET_CONFIG",
                "parameter": {},
            },
        }
        res = self.handler.handle_command(cmd)
        self.assertIsNotNone(res)
        self.assertEqual(res["data"]["status"], msg_proto.STATUS_SUCCESS)
        self.assertEqual(res["data"]["exit_code"], 0)
        config_data = json.loads(res["data"]["result_message"])
        self.assertEqual(config_data["hostname"], "TEST-PC")
        self.assertEqual(config_data["ip_address"], "192.168.1.50")

    def test_list_processes_returns_json_inventory(self):
        processes = [{"pid": 42, "name": "notepad.exe", "status": "running"}]
        with unittest.mock.patch(
            "backend.agent.command_handler.list_user_processes",
            return_value=processes,
        ):
            result = self.handler.dispatch_command("LIST_PROCESSES", {})
        self.assertEqual(result[0], msg_proto.STATUS_SUCCESS)
        self.assertEqual(json.loads(result[1]), {"processes": processes})

    def test_terminate_process_reports_restricted_operation_result(self):
        with unittest.mock.patch(
            "backend.agent.command_handler.terminate_user_process",
            return_value="Đã kết thúc notepad.exe (PID 42)",
        ) as terminate:
            result = self.handler.dispatch_command(
                "TERMINATE_PROCESS",
                {"pid": 42, "process_name": "notepad.exe"},
            )
        terminate.assert_called_once_with(42, "notepad.exe")
        self.assertEqual(result, (msg_proto.STATUS_SUCCESS, "Đã kết thúc notepad.exe (PID 42)", 0))

    def test_terminate_process_surfaces_safety_rejection(self):
        from backend.agent.process_control import ProcessControlError

        with unittest.mock.patch(
            "backend.agent.command_handler.terminate_user_process",
            side_effect=ProcessControlError("Không thể kết thúc chính Agent"),
        ):
            result = self.handler.dispatch_command(
                "TERMINATE_PROCESS",
                {"pid": 42, "process_name": "agent.exe"},
            )
        self.assertEqual(result, (msg_proto.STATUS_FAILED, "Không thể kết thúc chính Agent", 1))

    def test_terminate_process_group_dispatches_selected_pids(self):
        with patch(
            "backend.agent.command_handler.terminate_user_process_group",
            return_value="Đã yêu cầu kết thúc 2 tiến trình Zalo.exe",
        ) as terminate:
            result = self.handler.dispatch_command(
                "TERMINATE_PROCESS_GROUP",
                {"pids": [42, 43], "process_name": "Zalo.exe"},
            )
        self.assertEqual(
            result,
            (msg_proto.STATUS_SUCCESS, "Đã yêu cầu kết thúc 2 tiến trình Zalo.exe", 0),
        )
        terminate.assert_called_once_with([42, 43], "Zalo.exe")

    def test_process_group_command_validates_pid_list(self):
        valid = {"pids": [42, 43], "process_name": "Zalo.exe"}
        self.assertIsNone(validate_command_parameter("TERMINATE_PROCESS_GROUP", valid))
        invalid = {"pids": [42, 42], "process_name": "Zalo.exe"}
        self.assertIn("PID hợp lệ", validate_command_parameter("TERMINATE_PROCESS_GROUP", invalid))

    def test_power_commands_schedule_with_delay_and_local_cancel_message(self):
        handler = CommandHandler(
            client=self.mock_client,
            client_id=self.client_id,
            remote_access=MagicMock(enabled=True),
        )
        with patch("backend.agent.command_handler.platform.system", return_value="Windows"), \
             patch("backend.agent.command_handler.subprocess.run") as run:
            for cmd_type, flag in [("SHUTDOWN", "/s"), ("RESTART", "/r")]:
                status, result_message, exit_code = handler.dispatch_command(cmd_type, {})
                self.assertEqual((status, exit_code), (msg_proto.STATUS_SUCCESS, 0))
                expected_delay = "20"
                self.assertIn(f"{expected_delay} giây", result_message)
                self.assertIn("shutdown /a", result_message)
                args = run.call_args.args[0]
                self.assertEqual(args[1:4], [flag, "/t", expected_delay])
                self.assertIn("shutdown /a", args[-1])
                run.reset_mock()

    def test_power_commands_fail_on_unsupported_platform(self):
        handler = CommandHandler(
            client=self.mock_client,
            client_id=self.client_id,
            remote_access=MagicMock(enabled=True),
        )
        with patch("backend.agent.command_handler.platform.system", return_value="Linux"), \
             patch("backend.agent.command_handler.subprocess.run") as run:
            status, _, exit_code = handler.dispatch_command("SHUTDOWN", {})
        self.assertEqual((status, exit_code), (msg_proto.STATUS_FAILED, 1))
        run.assert_not_called()

    def test_power_commands_use_macos_system_events(self):
        handler = CommandHandler(
            client=self.mock_client,
            client_id=self.client_id,
            remote_access=MagicMock(enabled=True),
        )
        with patch("backend.agent.command_handler.platform.system", return_value="Darwin"), \
             patch("backend.agent.command_handler.subprocess.run") as run:
            for cmd_type, verb in [("SHUTDOWN", "shut down"), ("RESTART", "restart")]:
                status, result_message, exit_code = handler.dispatch_command(cmd_type, {})
                self.assertEqual((status, exit_code), (msg_proto.STATUS_SUCCESS, 0))
                self.assertIn("macOS", result_message)
                args = run.call_args.args[0]
                self.assertEqual(args[:2], ["/usr/bin/osascript", "-e"])
                self.assertIn(verb, args[2])
                run.reset_mock()

    def test_macos_power_permission_failure_is_reported(self):
        handler = CommandHandler(
            client=self.mock_client,
            client_id=self.client_id,
            remote_access=MagicMock(enabled=True),
        )
        failure = subprocess.CalledProcessError(1, ["osascript"], stderr="Not authorized")
        with patch("backend.agent.command_handler.platform.system", return_value="Darwin"), \
             patch("backend.agent.command_handler.subprocess.run", side_effect=failure):
            status, result_message, exit_code = handler.dispatch_command("SHUTDOWN", {})
        self.assertEqual((status, exit_code), (msg_proto.STATUS_FAILED, 1))
        self.assertIn("Automation", result_message)

    def test_power_commands_require_agent_opt_in(self):
        with patch("backend.agent.command_handler.subprocess.run") as run:
            status, result_message, exit_code = self.handler.dispatch_command("SHUTDOWN", {})
        self.assertEqual((status, exit_code), (msg_proto.STATUS_FAILED, 1))
        self.assertIn("chủ máy cho phép", result_message)
        run.assert_not_called()

    def test_handle_screen_simulation(self):
        for cmd_type in ["SCREEN"]:
            cmd = {
                "type": "command",
                "data": {
                    "command_id": f"cmd-{cmd_type}",
                    "command_type": cmd_type,
                    "parameter": {},
                },
            }
            res = self.handler.handle_command(cmd)
            self.assertIsNotNone(res)
            self.assertEqual(res["data"]["status"], msg_proto.STATUS_SUCCESS)
            self.assertEqual(res["data"]["exit_code"], 0)
            self.assertIn("Mô phỏng", res["data"]["result_message"])

    def test_handle_simulation_commands(self):
        for cmd_type in ["SHUTDOWN", "RESTART"]:
            cmd = {
                "type": "command",
                "data": {
                    "command_id": f"cmd-{cmd_type}",
                    "command_type": cmd_type,
                    "parameter": {},
                },
            }
            res = self.handler.handle_command(cmd)
            self.assertEqual(res["data"]["status"], msg_proto.STATUS_FAILED)
            self.assertIn("chủ máy cho phép", res["data"]["result_message"])

    def test_handle_unsupported_command(self):
        cmd = {
            "type": "command",
            "data": {
                "command_id": "cmd-bad",
                "command_type": "UNKNOWN_ACTION",
                "parameter": {},
            },
        }
        res = self.handler.handle_command(cmd)
        self.assertIsNotNone(res)
        self.assertEqual(res["data"]["status"], msg_proto.STATUS_FAILED)
        self.assertEqual(res["data"]["exit_code"], 1)

    def test_ignore_invalid_command(self):
        cmd = {"type": "command", "data": {}}
        res = self.handler.handle_command(cmd)
        self.assertIsNone(res)
        self.mock_client.send_raw.assert_not_called()


if __name__ == "__main__":
    unittest.main()
