import json
import threading
import unittest
from unittest.mock import Mock

from backend.server.admin_tcp_server import (
    MAX_ADMIN_MESSAGE_BYTES,
    MAX_ADMIN_RESPONSE_BYTES,
    AdminTcpServer,
    _AdminClientConn,
    _dump_line,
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

    def test_rpc_returns_explicit_error_when_response_exceeds_limit(self):
        conn = Mock()
        server = object.__new__(AdminTcpServer)
        server._dispatch = Mock(return_value={"result_message": "x" * MAX_ADMIN_RESPONSE_BYTES})
        request = json.dumps({"id": "request-1", "action": "test", "params": {}})

        server._process_line(conn, request)

        response = conn.send.call_args.args[0]
        self.assertEqual(response["id"], "request-1")
        self.assertFalse(response["ok"])
        self.assertEqual(response["status"], 413)

    def test_rpc_response_size_limit_supports_large_command_history(self):
        conn = Mock()
        server = object.__new__(AdminTcpServer)
        server._dispatch = Mock(return_value={"result_message": "x" * 180_000})
        request = json.dumps({"id": "request-2", "action": "commands.list", "params": {}})

        server._process_line(conn, request)

        response = conn.send.call_args.args[0]
        self.assertTrue(response["ok"])
        response_size = len(_dump_line(response))
        self.assertGreater(response_size, MAX_ADMIN_MESSAGE_BYTES)
        self.assertLessEqual(response_size, MAX_ADMIN_RESPONSE_BYTES)


if __name__ == "__main__":
    unittest.main()
