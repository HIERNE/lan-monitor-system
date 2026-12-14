import unittest
from unittest.mock import Mock, patch

from backend.agent.tray_app import TrayApp


class TrayAppTests(unittest.TestCase):
    def test_long_status_is_truncated_to_windows_tooltip_limit(self):
        app = TrayApp(
            client_id="client",
            hostname="host",
            server_address="server",
            is_connected_fn=lambda: False,
            on_reconnect_fn=lambda: None,
            on_exit_fn=lambda: None,
        )
        app._icon = Mock()

        with patch("backend.agent.tray_app.HAS_GUI", True):
            app.update_status(False, "x" * 200)

        self.assertEqual(len(app._icon.title), 127)


if __name__ == "__main__":
    unittest.main()
