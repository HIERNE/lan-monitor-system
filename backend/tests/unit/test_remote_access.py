import base64
import io
import tempfile
import unittest
import uuid
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException
from PIL import Image, ImageDraw

from backend.api.routes.remote_access import (
    PowerActionBody,
    _manager,
    schedule_client_power_action,
    schedule_power_action,
)
from backend.agent.remote_access import AgentRemoteAccess, RemoteAccessError
from backend.models.remote_screen_udp import MAX_FRAME_BYTES
from backend.services.remote_access import RemoteAccessManager, _PendingRequest, _Session


class FakeTcpClient:
    def __init__(self):
        self.messages = []

    def send_message(self, message):
        self.messages.append(message)
        return True


class TestAgentRemoteAccess(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "share"
        self.root.mkdir()
        (self.root / "notes.txt").write_text("approved text", encoding="utf-8")
        self.outside = Path(self.temp.name) / "outside.txt"
        self.outside.write_text("outside", encoding="utf-8")
        self.client = FakeTcpClient()
        self.client.host = "127.0.0.1"
        self.remote = AgentRemoteAccess(
            self.client,
            "agent-01",
            "secret",
            enabled=True,
            consented=True,
            file_roots=[str(self.root)],
        )
        self.remote._session_id = "session-01"
        self.remote._expires_at = float("inf")

    def tearDown(self):
        self.temp.cleanup()

    def test_file_browsing_preview_and_download_stay_in_allowlist(self):
        listing = self.remote._list_directory({"root_index": None})
        self.assertEqual(listing["roots"][0]["label"], "share")

        page = self.remote._list_directory({"root_index": 0, "path": ""})
        self.assertEqual(page["entries"][0]["name"], "notes.txt")
        preview = self.remote._preview_file({"root_index": 0, "path": "notes.txt"})
        self.assertEqual(preview["content"], "approved text")

        self.remote._download_file("request-01", "session-01", {"root_index": 0, "path": "notes.txt"})
        chunks = [message["data"]["content"] for message in self.client.messages
                  if message["data"]["kind"] == "download_chunk"]
        self.assertEqual(base64.b64decode("".join(chunks)), b"approved text")

        with self.assertRaises(RemoteAccessError):
            self.remote._resolve_path(
                {"root_index": 0, "path": "../outside.txt"},
                expected="file",
            )

    def test_preview_rejects_non_text_formats(self):
        (self.root / "page.html").write_text("<script>not previewed</script>", encoding="utf-8")
        with self.assertRaises(RemoteAccessError):
            self.remote._preview_file({"root_index": 0, "path": "page.html"})

    def test_screen_capture_is_bounded_jpeg(self):
        with patch("backend.agent.remote_access.ImageGrab.grab", return_value=Image.new("RGB", (20, 20))):
            frame = self.remote._capture_frame()
        self.assertTrue(frame.startswith(b"\xff\xd8"))
        self.assertLessEqual(len(frame), MAX_FRAME_BYTES)

    def test_dashboard_frame_preserves_full_hd_resolution(self):
        screen = Image.new("RGB", (1920, 1080), "#e8edf2")
        draw = ImageDraw.Draw(screen)
        for y in range(60, 1080, 80):
            draw.rectangle((30, y, 1890, y + 48), fill="#ffffff", outline="#bcc7d1")
            draw.text((55, y + 14), f"LAN Monitor dashboard row {y}", fill="#243447")

        with patch("backend.agent.remote_access.ImageGrab.grab", return_value=screen):
            frame = self.remote._capture_frame()

        with Image.open(io.BytesIO(frame)) as captured:
            self.assertEqual(captured.size, (1920, 1080))
        self.assertLessEqual(len(frame), MAX_FRAME_BYTES)

    def test_wqhd_frame_is_capped_at_qhd_dimensions(self):
        screen = Image.new("RGB", (2560, 1440), "#e8edf2")
        with patch("backend.agent.remote_access.ImageGrab.grab", return_value=screen):
            frame = self.remote._capture_frame()
        with Image.open(io.BytesIO(frame)) as captured:
            self.assertEqual(captured.size, (2560, 1440))
        self.assertLessEqual(len(frame), MAX_FRAME_BYTES)

    def test_screen_frame_shrinks_high_entropy_screens_to_fit_udp_limit(self):
        screen = Image.effect_noise((1920, 1080), 100).convert("RGB")
        with patch("backend.agent.remote_access.ImageGrab.grab", return_value=screen):
            frame = self.remote._capture_frame()
        self.assertLessEqual(len(frame), MAX_FRAME_BYTES)

    def test_screen_error_reports_the_capture_failure(self):
        stop_event = Mock()
        stop_event.is_set.return_value = False
        stop_event.wait.return_value = True
        self.remote._stop_event = stop_event
        self.remote._screen_enabled = True
        self.remote._udp_port = 9002
        self.remote._udp_key = b"k" * 32
        with (
            patch.object(
                self.remote,
                "_capture_frame",
                side_effect=RemoteAccessError("Khung hình vượt giới hạn truyền tải"),
            ),
            patch.object(self.remote, "_stop"),
        ):
            self.remote._screen_loop("session-01")
        error = next(
            message["data"]
            for message in self.client.messages
            if message["data"]["kind"] == "screen_error"
        )
        self.assertEqual(error["detail"], "Khung hình vượt giới hạn truyền tải")

    def test_screen_loop_sends_capture_as_udp_datagrams(self):
        self.remote._session_id = str(uuid.uuid4())
        self.remote._expires_at = float("inf")
        self.remote._screen_enabled = True
        self.remote._udp_port = 9002
        self.remote._udp_key = b"k" * 32
        stop_event = Mock()
        stop_event.is_set.return_value = False
        stop_event.wait.return_value = True
        self.remote._stop_event = stop_event
        udp_socket = Mock()
        with (
            patch("backend.agent.remote_access.socket.socket", return_value=udp_socket),
            patch.object(self.remote, "_capture_frame", return_value=b"jpeg"),
            patch("backend.agent.remote_access.build_frame_packets", return_value=[b"datagram"]),
            patch.object(self.remote, "_stop"),
        ):
            self.remote._screen_loop(self.remote._session_id)
        udp_socket.sendto.assert_called_once_with(b"datagram", (self.remote.client.host, 9002))
        udp_socket.close.assert_called_once()

    def test_start_command_installs_session_udp_key_and_port(self):
        self.remote._session_id = None
        key = b"session-key" * 2 + b"x" * 10
        self.assertEqual(len(key), 32)
        parameter = {
            "action": "start",
            "request_id": "request-udp",
            "session_id": str(uuid.uuid4()),
            "duration_seconds": 60,
            "udp_port": 9002,
            "udp_key": base64.urlsafe_b64encode(key).rstrip(b"=").decode("ascii"),
        }
        with patch("backend.agent.remote_access.threading.Thread") as thread_class:
            status, _, _ = self.remote.handle_command(parameter)
        self.assertEqual(status, "SUCCESS")
        self.assertEqual(self.remote._udp_key, key)
        self.assertEqual(self.remote._udp_port, 9002)
        thread_class.return_value.start.assert_called_once()

    def test_unconsented_agent_refuses_remote_session(self):
        agent = AgentRemoteAccess(
            self.client,
            "agent-01",
            "secret",
            enabled=True,
            consented=False,
            file_roots=[],
        )
        status, _, _ = agent.handle_command({
            "action": "start",
            "request_id": "request-01",
            "session_id": "session-01",
            "duration_seconds": 60,
        })
        self.assertEqual(status, "FAILED")
        self.assertFalse(agent._session_id)
        self.assertTrue(any(message["data"]["kind"] == "response" for message in self.client.messages))


class TestRemoteAccessManager(unittest.TestCase):
    def test_download_chunks_are_correlated_and_reassembled(self):
        manager = RemoteAccessManager()
        session = _Session("session-01", 7, "agent-01", datetime.max)
        manager._sessions[session.session_id] = session
        pending = _PendingRequest(session.session_id)
        manager._pending["request-01"] = pending
        payload = b"file bytes"
        encoded = base64.b64encode(payload).decode("ascii")
        manager.handle_agent_event({"data": {
            "client_id": "agent-01",
            "session_id": "session-01",
            "kind": "download_begin",
            "request_id": "request-01",
            "filename": "sample.txt",
            "size": len(payload),
            "chunk_count": 1,
        }})
        manager.handle_agent_event({"data": {
            "client_id": "agent-01",
            "session_id": "session-01",
            "kind": "download_chunk",
            "request_id": "request-01",
            "chunk_index": 0,
            "content": encoded,
        }})
        manager.handle_agent_event({"data": {
            "client_id": "agent-01",
            "session_id": "session-01",
            "kind": "download_end",
            "request_id": "request-01",
        }})
        self.assertTrue(pending.event.is_set())
        self.assertEqual(pending.result, {"filename": "sample.txt", "content": payload})

    def test_request_events_must_match_their_session(self):
        manager = RemoteAccessManager()
        session = _Session("session-01", 7, "agent-01", datetime.max)
        manager._sessions[session.session_id] = session
        pending = _PendingRequest(session.session_id)
        manager._pending["request-01"] = pending
        manager.handle_agent_event({"data": {
            "client_id": "agent-01",
            "session_id": "another-session",
            "kind": "response",
            "request_id": "request-01",
            "ok": True,
            "payload": {"unexpected": True},
        }})
        self.assertFalse(pending.event.is_set())

    def test_download_rejects_out_of_range_chunks(self):
        manager = RemoteAccessManager()
        session = _Session("session-01", 7, "agent-01", datetime.max)
        manager._sessions[session.session_id] = session
        pending = _PendingRequest(session.session_id)
        manager._pending["request-01"] = pending
        manager.handle_agent_event({"data": {
            "client_id": "agent-01",
            "session_id": "session-01",
            "kind": "download_begin",
            "request_id": "request-01",
            "filename": "sample.txt",
            "size": 1,
            "chunk_count": 1,
        }})
        manager.handle_agent_event({"data": {
            "client_id": "agent-01",
            "session_id": "session-01",
            "kind": "download_chunk",
            "request_id": "request-01",
            "chunk_index": 1,
            "content": base64.b64encode(b"x").decode("ascii"),
        }})
        self.assertTrue(pending.event.is_set())
        self.assertIn("chunk không hợp lệ", pending.error)


class TestRemoteAccessTransportGuard(unittest.TestCase):
    def setUp(self):
        self.manager = object()
        runtime = SimpleNamespace(config=SimpleNamespace(
            agent_token="test-token",
            tls_certfile="server.crt",
            tls_keyfile="server.key",
        ), commands=SimpleNamespace(send_command=Mock(return_value={"status": "SENT"})))
        self.app = SimpleNamespace(
            state=SimpleNamespace(remote_access=self.manager, runtime=runtime)
        )

    def request(self, *, host, method="GET", origin=None, scheme="http"):
        headers = {} if origin is None else {"origin": origin}
        return SimpleNamespace(
            app=self.app,
            client=SimpleNamespace(host=host),
            headers=headers,
            method=method,
            url=SimpleNamespace(scheme=scheme),
        )

    def test_loopback_read_requests_without_origin_are_allowed_for_local_dev(self):
        self.assertIs(_manager(self.request(host="127.0.0.1")), self.manager)

    def test_loopback_requests_with_loopback_origin_remain_allowed(self):
        request = self.request(host="127.0.0.1", origin="http://localhost:5173")
        self.assertIs(_manager(request), self.manager)

    def test_non_loopback_http_requests_still_require_https(self):
        with self.assertRaises(HTTPException) as raised:
            _manager(self.request(host="192.168.1.20", origin=None))
        self.assertEqual(raised.exception.status_code, 503)

    def test_mutating_loopback_requests_still_require_a_loopback_origin(self):
        with self.assertRaises(HTTPException) as raised:
            _manager(self.request(host="127.0.0.1", method="POST"))
        self.assertEqual(raised.exception.status_code, 503)

    def test_power_action_targets_the_owned_active_session_and_records_audit(self):
        manager = Mock()
        session = _Session("session-01", 7, "agent-01", datetime.max)
        row = {
            "command_id": "cmd-remote-power",
            "client_id": "agent-01",
            "command_type": "SHUTDOWN",
            "parameter": '{"delay_seconds": 60}',
            "status": "PENDING",
            "result_message": None,
            "exit_code": None,
            "created_at": datetime.now(),
            "completed_at": None,
        }
        request = self.request(host="127.0.0.1", method="POST", origin="http://localhost:5173")
        with patch("backend.api.routes.remote_access._manager", return_value=manager), \
             patch("backend.api.routes.remote_access._session", return_value=session), \
             patch("backend.api.routes.remote_access._commands.create") as create_command, \
             patch("backend.api.routes.remote_access._commands.get", return_value=row), \
             patch("backend.api.routes.remote_access.uuid.uuid4") as uuid4:
            uuid4.return_value.hex = "remote-power"
            result = schedule_power_action(
                "session-01",
                PowerActionBody(action="shutdown"),
                request,
                SimpleNamespace(user_id=7),
            )

        self.assertEqual(result.command_type, "SHUTDOWN")
        create_command.assert_called_once_with(
            "cmd-remote-power",
            "agent-01",
            "SHUTDOWN",
            {"delay_seconds": 60},
        )
        request.app.state.runtime.commands.send_command.assert_called_once()
        manager.audit_action.assert_called_once_with(session, "shutdown_requested", "sent")

    def test_dashboard_power_action_targets_selected_client_without_a_session(self):
        manager = Mock()
        row = {
            "command_id": "cmd-dashboard-power",
            "client_id": "agent-02",
            "command_type": "RESTART",
            "parameter": '{"delay_seconds": 20}',
            "status": "PENDING",
            "result_message": None,
            "exit_code": None,
            "created_at": datetime.now(),
            "completed_at": None,
        }
        request = self.request(host="127.0.0.1", method="POST", origin="http://localhost:5173")
        with patch("backend.api.routes.remote_access._manager", return_value=manager), \
             patch("backend.api.routes.remote_access._clients.exists", return_value=True), \
             patch("backend.api.routes.remote_access._commands.create") as create_command, \
             patch("backend.api.routes.remote_access._commands.get", return_value=row), \
             patch("backend.api.routes.remote_access.uuid.uuid4") as uuid4:
            uuid4.return_value.hex = "0123456789abcdef"
            result = schedule_client_power_action(
                "agent-02",
                PowerActionBody(action="restart"),
                request,
                SimpleNamespace(user_id=7),
            )

        self.assertEqual(result.client_id, "agent-02")
        self.assertEqual(result.command_type, "RESTART")
        create_command.assert_called_once_with(
            "cmd-0123456789abcdef",
            "agent-02",
            "RESTART",
            {"delay_seconds": 20},
        )
        request.app.state.runtime.commands.send_command.assert_called_once()
        manager.audit_client_action.assert_called_once_with(
            actor_user_id=7,
            client_id="agent-02",
            action="restart_requested",
            outcome="sent",
        )

    def test_dashboard_power_action_audits_when_agent_is_offline(self):
        manager = Mock()
        request = self.request(host="127.0.0.1", method="POST", origin="http://localhost:5173")
        request.app.state.runtime.commands.send_command.return_value = {
            "status": "FAILED",
            "detail": "client offline",
        }
        with patch("backend.api.routes.remote_access._manager", return_value=manager), \
             patch("backend.api.routes.remote_access._clients.exists", return_value=True), \
             patch("backend.api.routes.remote_access._commands.create"), \
             patch("backend.api.routes.remote_access._commands.set_failed") as set_failed, \
             patch("backend.api.routes.remote_access.uuid.uuid4") as uuid4:
            uuid4.return_value.hex = "0123456789abcdef"
            with self.assertRaises(HTTPException) as raised:
                schedule_client_power_action(
                    "agent-02",
                    PowerActionBody(action="shutdown"),
                    request,
                    SimpleNamespace(user_id=7),
                )

        self.assertEqual(raised.exception.status_code, 409)
        set_failed.assert_called_once_with("cmd-0123456789abcdef", "FAILED", "client offline")
        manager.audit_client_action.assert_called_once_with(
            actor_user_id=7,
            client_id="agent-02",
            action="shutdown_requested",
            outcome="failed",
        )


if __name__ == "__main__":
    unittest.main()
