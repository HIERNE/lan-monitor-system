import threading
import unittest
from unittest.mock import call, patch

from backend.agent.main import AgentApp


class AgentAppStartTests(unittest.TestCase):
    def test_initial_connection_precedes_background_reconnect_worker(self):
        app = AgentApp.__new__(AgentApp)
        app._stop_event = threading.Event()
        app.tcp_client = unittest.mock.Mock()
        app.heartbeat_worker = unittest.mock.Mock()
        app.monitor_interval = 5.0
        app.enable_tray = True
        app.tray = unittest.mock.Mock()

        with patch("backend.agent.main.threading.Thread") as thread_factory:
            app.start()

        self.assertEqual(
            app.tcp_client.method_calls,
            [call.connect(), call.start_background_workers()],
        )
        app.tcp_client.connect.assert_called_once_with()
        thread_factory.return_value.start.assert_called_once_with()

    def test_disconnect_stops_an_active_remote_session(self):
        app = AgentApp.__new__(AgentApp)
        app.tray = unittest.mock.Mock()
        app.remote_access = unittest.mock.Mock()

        app._on_tcp_status(False, "connection lost")

        app.tray.update_status.assert_called_once_with(False, "connection lost")
        app.remote_access.stop_local.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
