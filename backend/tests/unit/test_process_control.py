import json
import unittest
from unittest.mock import Mock, patch

import psutil

from backend.models import message as protocol
from backend.agent.process_control import (
    ProcessControlError,
    list_user_processes,
    terminate_user_process,
)


class ProcessControlTests(unittest.TestCase):
    def test_list_only_includes_unprotected_processes_owned_by_agent_user(self):
        entries = [
            _ProcessInfo(120, "editor.exe", "DOMAIN\\student", "running"),
            _ProcessInfo(121, "other.exe", "DOMAIN\\other", "running"),
            _ProcessInfo(122, "explorer.exe", "DOMAIN\\student", "running"),
            _ProcessInfo(123, "system.exe", "DOMAIN\\student", "running"),
            _ProcessInfo(124, "LANMonitorAgent.exe", "DOMAIN\\student", "running"),
        ]
        with (
            patch("backend.agent.process_control._current_username", return_value="DOMAIN\\student"),
            patch("backend.agent.process_control.os.getpid", return_value=123),
            patch("backend.agent.process_control.psutil.process_iter", return_value=entries),
        ):
            processes = list_user_processes()
        self.assertEqual(processes, [{"pid": 120, "name": "editor.exe", "status": "running"}])

    def test_process_list_fits_protocol_message_limit(self):
        entries = [
            _ProcessInfo(pid, "😀" * 130, "student", "running")
            for pid in range(1000, 1200)
        ]
        with (
            patch("backend.agent.process_control._current_username", return_value="student"),
            patch("backend.agent.process_control.os.getpid", return_value=9999),
            patch("backend.agent.process_control.psutil.process_iter", return_value=entries),
        ):
            processes = list_user_processes()

        result_message = json.dumps({"processes": processes}, ensure_ascii=False)
        packet = protocol.encode_message(
            protocol.build_command_result("cmd-test", "client-test", "SUCCESS", result_message, 0)
        )
        self.assertLessEqual(len(packet), protocol.MAX_MESSAGE_BYTES)

    def test_terminate_checks_identity_and_waits_for_selected_process(self):
        current = Mock(pid=999, username=Mock(return_value="DOMAIN\\student"))
        target = Mock(pid=120, username=Mock(return_value="DOMAIN\\student"))
        target.name.return_value = "editor.exe"
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, target]),
        ):
            message = terminate_user_process(120, "EDITOR.EXE")
        target.terminate.assert_called_once_with()
        target.wait.assert_called_once_with(timeout=5)
        self.assertEqual(message, "Đã kết thúc editor.exe (PID 120)")

    def test_terminate_rejects_protected_process(self):
        current = Mock(pid=999, username=Mock(return_value="student"))
        target = Mock(pid=120)
        target.name.return_value = "explorer.exe"
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, target]),
        ):
            with self.assertRaisesRegex(ProcessControlError, "tiến trình hệ thống"):
                terminate_user_process(120, "explorer.exe")
        target.terminate.assert_not_called()

    def test_terminate_rejects_agent_process_name(self):
        current = Mock(pid=999, username=Mock(return_value="DOMAIN\\student"))
        target = Mock(pid=120)
        target.name.return_value = "LANMonitorAgent.exe"
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, target]),
        ):
            with self.assertRaisesRegex(ProcessControlError, "kết thúc Agent"):
                terminate_user_process(120, "LANMonitorAgent.exe")
        target.terminate.assert_not_called()

    def test_terminate_rejects_stale_name_and_other_users(self):
        current = Mock(pid=999, username=Mock(return_value="student"))
        changed = Mock(pid=120)
        changed.name.return_value = "new.exe"
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, changed]),
        ):
            with self.assertRaisesRegex(ProcessControlError, "đã thay đổi"):
                terminate_user_process(120, "old.exe")

        current = Mock(pid=999, username=Mock(return_value="student"))
        other_user = Mock(pid=120, username=Mock(return_value="OTHERDOMAIN\\student"))
        other_user.name.return_value = "editor.exe"
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, other_user]),
        ):
            with self.assertRaisesRegex(ProcessControlError, "cùng người dùng"):
                terminate_user_process(120, "editor.exe")
        other_user.terminate.assert_not_called()

    def test_terminate_rejects_system_pid_and_agent_process(self):
        with self.assertRaisesRegex(ProcessControlError, "PID không hợp lệ"):
            terminate_user_process(4, "System")
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control.psutil.Process"),
        ):
            with self.assertRaisesRegex(ProcessControlError, "chính Agent"):
                terminate_user_process(999, "agent.exe")

    def test_terminate_surfaces_access_denied(self):
        current = Mock(pid=999, username=Mock(return_value="student"))
        target = Mock(pid=120, username=Mock(return_value="student"))
        target.name.return_value = "editor.exe"
        target.terminate.side_effect = psutil.AccessDenied(pid=120)
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, target]),
        ):
            with self.assertRaisesRegex(ProcessControlError, "không có quyền"):
                terminate_user_process(120, "editor.exe")


class _ProcessInfo:
    def __init__(self, pid, name, username, status):
        self.info = {"pid": pid, "name": name, "username": username, "status": status}


if __name__ == "__main__":
    unittest.main()
