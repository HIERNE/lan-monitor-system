import threading
import unittest
from unittest.mock import Mock

from backend.server.admin_tcp_server import (
    MAX_ADMIN_MESSAGE_BYTES,
    AdminTcpServer,
    _AdminClientConn,
)
from backend.server.tcp_server import create_tls_context


class _ChunkSocket:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.closed = False

    def recv(self, _size):
        return self.chunks.pop(0) if self.chunks else b""

    def close(self):
        self.closed = True


class AdminTcpServerTests(unittest.TestCase):
    def test_tls_context_is_required_for_admin_server(self):
        with self.assertRaisesRegex(ValueError, "Admin TCP"):
            create_tls_context("", "", required=True)

    def test_closes_connection_when_unterminated_message_exceeds_limit(self):
        sock = _ChunkSocket([b"x" * MAX_ADMIN_MESSAGE_BYTES, b"x"])
        conn = _AdminClientConn(sock, ("127.0.0.1", 12345))
        server = object.__new__(AdminTcpServer)
        server._stop_event = threading.Event()
        server._conns_lock = threading.Lock()
        server._conns = {conn}
        server._process_line = Mock()

        server._handle_conn(conn)

        self.assertTrue(sock.closed)
        server._process_line.assert_not_called()
        self.assertNotIn(conn, server._conns)


if __name__ == "__main__":
    unittest.main()
