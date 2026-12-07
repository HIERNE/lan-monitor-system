"""Unit tests cho CommandHandler (TV2 - Trần Minh Khâm).
Kiểm tra xử lý các loại lệnh PING_TEST, GET_CONFIG, SHUTDOWN, RESTART, SCREEN và lệnh không hỗ trợ.
"""

import json
import unittest
from unittest.mock import MagicMock, patch

from backend.agent.command_handler import CommandHandler
from backend.models import message as msg_proto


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
                expected_delay = "20" if cmd_type == "RESTART" else "60"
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
