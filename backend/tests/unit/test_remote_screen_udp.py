import socket
import threading
import unittest
import uuid

from backend.models.remote_screen_udp import MAX_DATAGRAM_BYTES, build_frame_packets
from backend.server.remote_screen_udp import RemoteScreenUdpServer


class RemoteScreenUdpTests(unittest.TestCase):
    def setUp(self):
        self.received = []
        self.server = RemoteScreenUdpServer(
            lambda session_id, client_id, frame: self.received.append(
                (session_id, client_id, frame)
            )
        )
        self.session_id = str(uuid.uuid4())
        self.client_id = "agent-01"
        self.key = b"k" * 32
        self.server.register_session(
            self.session_id,
            self.client_id,
            "192.168.1.20",
            self.key,
            float("inf"),
        )

    def test_reassembles_authenticated_out_of_order_frame(self):
        frame = bytes(range(256)) * 12
        packets = build_frame_packets(self.session_id, 1, frame, self.key)
        self.assertGreater(len(packets), 1)
        self.assertTrue(all(len(packet) <= MAX_DATAGRAM_BYTES for packet in packets))

        completed = None
        for packet in reversed(packets):
            completed = self.server._accept_packet(packet, "192.168.1.20") or completed

        self.assertEqual(completed, (self.session_id, self.client_id, frame))

    def test_rejects_bad_authentication_and_wrong_agent_address(self):
        packet = build_frame_packets(self.session_id, 1, b"jpeg-bytes", self.key)[0]
        tampered = packet[:-1] + bytes([packet[-1] ^ 1])

        self.assertIsNone(self.server._accept_packet(tampered, "192.168.1.20"))
        self.assertIsNone(self.server._accept_packet(packet, "192.168.1.99"))
        self.assertEqual(self.received, [])

    def test_rejects_replayed_frame_after_completed_frame(self):
        frame = b"complete-jpeg"
        packet = build_frame_packets(self.session_id, 1, frame, self.key)[0]

        self.assertEqual(
            self.server._accept_packet(packet, "192.168.1.20"),
            (self.session_id, self.client_id, frame),
        )
        self.assertIsNone(self.server._accept_packet(packet, "192.168.1.20"))

    def test_missing_chunk_is_not_delivered(self):
        packets = build_frame_packets(self.session_id, 1, b"x" * 3000, self.key)
        for packet in packets[:-1]:
            self.assertIsNone(self.server._accept_packet(packet, "192.168.1.20"))
        self.assertEqual(self.received, [])

    def test_udp_listener_delivers_completed_frame(self):
        received = []
        delivered = threading.Event()

        def on_frame(session_id, client_id, frame):
            received.append((session_id, client_id, frame))
            delivered.set()

        server = RemoteScreenUdpServer(
            on_frame,
            host="127.0.0.1",
            port=0,
        )
        session_id = str(uuid.uuid4())
        frame = b"jpeg-frame"
        server.start_background()
        try:
            server.register_session(
                session_id,
                self.client_id,
                "127.0.0.1",
                self.key,
                float("inf"),
            )
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                for packet in build_frame_packets(session_id, 1, frame, self.key):
                    sender.sendto(packet, ("127.0.0.1", server.port))
            self.assertTrue(delivered.wait(1))
            self.assertEqual(received, [(session_id, self.client_id, frame)])
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main()
