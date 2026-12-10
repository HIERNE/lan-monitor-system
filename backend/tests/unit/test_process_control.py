import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psutil

from backend.models import message as protocol
from backend.agent.process_control import (
    ProcessControlError,
    list_user_processes,
    terminate_user_process,
    terminate_user_process_group,
)


class ProcessControlTests(unittest.TestCase):
    def test_list_only_includes_visible_unprotected_processes_owned_by_agent_user(self):
        entries = [
            _ProcessInfo(120, "editor.exe", "DOMAIN\\student", "running"),
            _ProcessInfo(121, "other.exe", "DOMAIN\\other", "running"),
            _ProcessInfo(122, "explorer.exe", "DOMAIN\\student", "running"),
            _ProcessInfo(123, "system.exe", "DOMAIN\\student", "running"),
            _ProcessInfo(124, "LANMonitorAgent.exe", "DOMAIN\\student", "running"),
        ]
        with (
            patch("backend.agent.process_control._current_username", return_value="DOMAIN\\student"),
            patch(
                "backend.agent.process_control._visible_application_processes",
                return_value={120: "Editor", 121: "Other user's window", 122: "Explorer"},
            ),
            patch("backend.agent.process_control.os.getpid", return_value=123),
            patch("backend.agent.process_control.psutil.process_iter", return_value=entries),
        ):
            processes = list_user_processes()
        self.assertEqual(processes, [{
            "pid": 120,
            "name": "editor.exe",
            "status": "running",
            "window_title": "Editor",
        }])

    def test_process_list_fits_protocol_message_limit(self):
        entries = [
            _ProcessInfo(pid, "😀" * 130, "student", "running")
            for pid in range(1000, 1200)
        ]
        with (
            patch("backend.agent.process_control._current_username", return_value="student"),
            patch(
                "backend.agent.process_control._visible_application_processes",
                return_value={pid: "Window" for pid in range(1000, 1200)},
            ),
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
            patch("backend.agent.process_control._visible_application_processes", return_value={120: "Editor"}),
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
            patch("backend.agent.process_control._visible_application_processes", return_value={120: "Editor"}),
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
            patch("backend.agent.process_control._visible_application_processes", return_value={120: "Editor"}),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, target]),
        ):
            with self.assertRaisesRegex(ProcessControlError, "không có quyền"):
                terminate_user_process(120, "editor.exe")

    def test_terminate_rejects_process_without_visible_taskbar_window(self):
        current = Mock(pid=999, username=Mock(return_value="student"))
        target = Mock(pid=120, username=Mock(return_value="student"))
        target.name.return_value = "editor.exe"
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control._visible_application_processes", return_value={}),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, target]),
        ):
            with self.assertRaisesRegex(ProcessControlError, "đang mở trên Agent"):
                terminate_user_process(120, "editor.exe")
        target.terminate.assert_not_called()

    def test_terminate_group_closes_all_selected_pids_for_one_app(self):
        current = Mock(pid=999, username=Mock(return_value="DOMAIN\\student"))
        first = Mock(pid=120, username=Mock(return_value="DOMAIN\\student"))
        second = Mock(pid=121, username=Mock(return_value="DOMAIN\\student"))
        first.name.return_value = "Zalo.exe"
        second.name.return_value = "Zalo.exe"
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch(
                "backend.agent.process_control._visible_application_processes",
                return_value={120: "Zalo", 121: "Zalo"},
            ),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, first, second]),
        ):
            message = terminate_user_process_group([120, 121], "zalo.exe")
        first.terminate.assert_called_once_with()
        second.terminate.assert_called_once_with()
        first.wait.assert_called_once_with(timeout=5)
        second.wait.assert_called_once_with(timeout=5)
        self.assertIn("2 tiến trình", message)

    def test_terminate_group_rejects_duplicates_or_non_visible_pids(self):
        with self.assertRaisesRegex(ProcessControlError, "PID không hợp lệ"):
            terminate_user_process_group([120, 120], "Zalo.exe")

        current = Mock(pid=999, username=Mock(return_value="student"))
        target = Mock(pid=120, username=Mock(return_value="student"))
        target.name.return_value = "Zalo.exe"
        with (
            patch("backend.agent.process_control.os.getpid", return_value=999),
            patch("backend.agent.process_control._visible_application_processes", return_value={}),
            patch("backend.agent.process_control.psutil.Process", side_effect=[current, target]),
        ):
            with self.assertRaisesRegex(ProcessControlError, "đang mở trên Agent"):
                terminate_user_process_group([120], "Zalo.exe")
        target.terminate.assert_not_called()

    def test_mac_process_listing_uses_foreground_application_processes(self):
        active_app = Mock()
        active_app.activationPolicy.return_value = 0
        active_app.processIdentifier.return_value = 120
        active_app.localizedName.return_value = "Zalo"
        background_app = Mock()
        background_app.activationPolicy.return_value = 1
        workspace = Mock()
        workspace.runningApplications.return_value = [active_app, background_app]
        appkit = SimpleNamespace(
            NSApplicationActivationPolicyRegular=0,
            NSWorkspace=SimpleNamespace(sharedWorkspace=Mock(return_value=workspace)),
        )
        with patch.dict(sys.modules, {"AppKit": appkit}):
            from backend.agent.process_control import _mac_foreground_processes

            processes = _mac_foreground_processes()
        self.assertEqual(processes, {120: "Zalo"})


class _ProcessInfo:
    def __init__(self, pid, name, username, status):
        self.info = {"pid": pid, "name": name, "username": username, "status": status}


if __name__ == "__main__":
    unittest.main()
