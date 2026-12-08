"""Kiểm thử MySQL (TV4): TC-02, TC-07, TC-08 và luồng Agent -> TCP -> MySQL.

Cần MySQL đang chạy và .env đúng. Không kết nối được thì các test tự bỏ qua.
Dữ liệu thử dùng client_id bắt đầu bằng 'TEST:' và được xóa sau mỗi test.
"""

import json
import socket
import time
import unittest
from datetime import timedelta

from backend.database import db_connection as db
from backend.database.init_db import init_db
from backend.repositories.client_repository import ClientRepository
from backend.repositories.command_repository import CommandRepository
from backend.repositories.metrics_repository import MetricsRepository
from backend.repositories.utils import parse_ts, utcnow
from backend.server.main import build_runtime
from backend.server.tcp_server import ServerConfig
from backend.services.monitoring_service import DbEventHandler
from backend.tests.sample_data import sample_monitor_data

CLIENT_ID = "TEST:00:11:22:33:44:55"


def _event(data, received_at=None):
    at = received_at or utcnow()
    return {"type": "monitor", "data": data, "received_at": at.isoformat() + "Z"}


class MySqlTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            if not db.ping():
                raise RuntimeError("ping thất bại")
            init_db()
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"MySQL không khả dụng: {exc}")

    def setUp(self):
        self.clients = ClientRepository()
        self.metrics = MetricsRepository()
        self.commands = CommandRepository()
        self.handler = DbEventHandler()
        self._cleanup()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        with db.transaction() as cur:
            cur.execute("DELETE FROM clients WHERE client_id LIKE 'TEST:%'")

    def _monitor(self, **override):
        data = sample_monitor_data()
        data.update(client_id=CLIENT_ID, mac_address=CLIENT_ID[5:])
        data.update(override)
        return data


class TestRepositoryAndHandler(MySqlTestCase):
    def test_tc02_monitor_creates_client_and_metric(self):
        self.handler.on_monitor(_event(self._monitor()))
        client = self.clients.get(CLIENT_ID)
        self.assertEqual(client["hostname"], "PC-LAB-01")
        self.assertEqual(client["status"], "Online")
        self.assertEqual(client["ram_total"], 16000000000)
        self.assertEqual(self.metrics.count_for_client(CLIENT_ID), 1)
        latest = self.metrics.latest(CLIENT_ID)
        self.assertEqual(latest["cpu_usage"], 12.5)
        self.assertEqual(latest["disk_used"], 200000000000)

    def test_monitor_twice_keeps_only_latest_metric(self):
        start = utcnow()
        self.handler.on_monitor(_event(self._monitor(), start))
        self.handler.on_monitor(
            _event(
                self._monitor(hostname="PC-RENAMED", cpu_usage=50.0),
                start + timedelta(seconds=60),
            )
        )
        self.assertEqual(len(self.clients.list_all()) >= 1, True)
        self.assertEqual(self.clients.get(CLIENT_ID)["hostname"], "PC-RENAMED")
        self.assertEqual(self.metrics.count_for_client(CLIENT_ID), 1)
        self.assertEqual(self.metrics.latest(CLIENT_ID)["cpu_usage"], 50.0)

    def test_missing_optional_fields_keep_old_values(self):
        self.handler.on_monitor(_event(self._monitor()))
        minimal = {"client_id": CLIENT_ID, "hostname": "PC-LAB-01"}
        self.handler.on_monitor(_event(minimal))
        self.assertEqual(self.clients.get(CLIENT_ID)["cpu_name"], "Intel(R) Core(TM) i5")

    def test_bad_types_do_not_break_insert(self):
        self.handler.on_monitor(_event(self._monitor(ram_total="abc", cpu_usage=None)))
        self.assertEqual(self.metrics.count_for_client(CLIENT_ID), 1)

    def test_heartbeat_unknown_client_is_ignored(self):
        self.handler.on_heartbeat(_event({"client_id": "TEST:unknown"}))
        self.assertIsNone(self.clients.get("TEST:unknown"))

    def test_tc07_timeout_marks_offline_then_monitor_marks_online(self):
        self.handler.on_monitor(_event(self._monitor()))
        last_seen = self.clients.get(CLIENT_ID)["last_seen"]
        self.handler.on_client_timeout({
            "client_id": CLIENT_ID,
            "last_seen": last_seen.isoformat() + "Z",
            "reason": "timeout",
        })
        self.assertEqual(self.clients.get(CLIENT_ID)["status"], "Offline")
        self.handler.on_monitor(_event(self._monitor()))
        self.assertEqual(self.clients.get(CLIENT_ID)["status"], "Online")

    def test_stale_offline_event_does_not_override_reconnect(self):
        self.handler.on_monitor(_event(self._monitor()))
        old = (utcnow() - timedelta(seconds=60)).isoformat() + "Z"
        self.handler.on_client_disconnected({"client_id": CLIENT_ID, "last_seen": old})
        self.assertEqual(self.clients.get(CLIENT_ID)["status"], "Online")

    def test_command_lifecycle(self):
        self.handler.on_monitor(_event(self._monitor()))
        self.commands.create("TEST-cmd-1", CLIENT_ID, "PING_TEST", {})
        self.assertEqual(self.commands.get("TEST-cmd-1")["status"], "PENDING")
        self.handler.on_command_result({"type": "command_result", "data": {
            "client_id": CLIENT_ID, "command_id": "TEST-cmd-1", "status": "SUCCESS",
            "result_message": "pong", "exit_code": 0}})
        row = self.commands.get("TEST-cmd-1")
        self.assertEqual(
            (row["status"], row["result_message"], row["exit_code"]),
            ("SUCCESS", "pong", 0),
        )
        self.assertIsNotNone(row["completed_at"])

    def test_metric_db_interval_keeps_latest_written_sample(self):
        start = utcnow()
        for index, cpu_usage in enumerate((10.0, 20.0, 30.0)):
            self.handler.on_monitor(
                _event(
                    self._monitor(cpu_usage=cpu_usage),
                    start + timedelta(seconds=index * 10),
                )
            )
        self.assertEqual(self.metrics.count_for_client(CLIENT_ID), 1)
        self.assertEqual(self.metrics.latest(CLIENT_ID)["cpu_usage"], 10.0)

        self.handler.on_monitor(
            _event(self._monitor(cpu_usage=40.0), start + timedelta(seconds=60))
        )
        self.assertEqual(self.metrics.count_for_client(CLIENT_ID), 1)
        self.assertEqual(self.metrics.latest(CLIENT_ID)["cpu_usage"], 40.0)

    def test_readable_views_format_metrics_clients_and_commands(self):
        self.handler.on_monitor(_event(self._monitor()))
        metric = db.query_one(
            """
            SELECT `CPU sử dụng (%)` AS cpu_percent,
                   `RAM đã dùng (GiB)` AS ram_used_gib,
                   `Uptime` AS uptime,
                   `Thu thập lúc (UTC+7)` AS collected_local
            FROM v_client_metrics_readable
            WHERE client_id = %s
            """,
            (CLIENT_ID,),
        )
        self.assertEqual(float(metric["cpu_percent"]), 12.5)
        self.assertEqual(float(metric["ram_used_gib"]), 7.45)
        self.assertEqual(metric["uptime"], "0 ngày 1 giờ 0 phút 0 giây")
        self.assertEqual(metric["collected_local"], "18/11/2026 09:00:00")

        client = db.query_one(
            "SELECT `Tên máy` AS hostname, `Trạng thái` AS status "
            "FROM v_clients_readable WHERE `Mã máy` = %s",
            (CLIENT_ID,),
        )
        self.assertEqual((client["hostname"], client["status"]), ("PC-LAB-01", "Đang hoạt động"))

        self.commands.create("TEST-readable-view", CLIENT_ID, "PING_TEST", {})
        command = db.query_one(
            "SELECT `Loại lệnh` AS command_type, `Trạng thái` AS status "
            "FROM v_commands_readable WHERE `Mã lệnh` = %s",
            ("TEST-readable-view",),
        )
        self.assertEqual((command["command_type"], command["status"]), ("PING_TEST", "Đang chờ"))

    def test_notifier_error_does_not_break_handler(self):
        def boom(kind, payload):
            raise RuntimeError("x")
        handler = DbEventHandler(notifier=boom)
        handler.on_monitor(_event(self._monitor()))
        self.assertEqual(self.metrics.count_for_client(CLIENT_ID), 1)

    def test_parse_ts_variants(self):
        self.assertEqual(parse_ts("2026-11-18T02:00:00.000+00:00"), parse_ts("2026-11-18T02:00:00Z"))
        self.assertIsNone(parse_ts("not a date"))


class TestEndToEnd(MySqlTestCase):
    """Agent giả -> TCP Server thật -> DbEventHandler -> MySQL."""

    def test_agent_packet_reaches_mysql_and_timeout_sets_offline(self):
        runtime = build_runtime(
            ServerConfig(host="127.0.0.1", port=0, heartbeat_timeout_sec=1.0),
            handler=DbEventHandler(),
        )
        runtime.server.start_background()
        try:
            with socket.create_connection(("127.0.0.1", runtime.server.bound_port)) as sock:
                line = json.dumps({"type": "monitor", "data": self._monitor()}) + "\n"
                sock.sendall(line.encode("utf-8"))
                self._wait(lambda: self.clients.get(CLIENT_ID) is not None)
                self.assertEqual(self.clients.get(CLIENT_ID)["status"], "Online")
                self.assertEqual(self.metrics.count_for_client(CLIENT_ID), 1)
                # không gửi gì thêm -> quá timeout 1s thì Offline
                self._wait(lambda: self.clients.get(CLIENT_ID)["status"] == "Offline", 6)
        finally:
            runtime.server.stop()

    def _wait(self, condition, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return
            time.sleep(0.1)
        self.fail("điều kiện không đạt trong thời gian chờ")


if __name__ == "__main__":
    unittest.main()
