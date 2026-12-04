import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from backend.services import monitoring_service
from backend.services.monitoring_service import DbEventHandler


class MetricsServiceTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"METRICS_DB_INTERVAL_SEC": "60"})
        self.environment.start()
        self.transaction_patch = patch("backend.services.monitoring_service.transaction")
        self.transaction = self.transaction_patch.start()
        self.transaction.return_value.__enter__.return_value = object()
        self.clients = Mock()
        self.metrics = Mock()
        self.clients.get_status.return_value = None
        self.file_writer_patch = patch(
            "backend.services.monitoring_service._write_metrics_file"
        )
        self.file_writer = self.file_writer_patch.start()
        self.handler = DbEventHandler(clients=self.clients, metrics=self.metrics)

    def tearDown(self):
        self.file_writer_patch.stop()
        self.transaction_patch.stop()
        self.environment.stop()

    @staticmethod
    def event(received_at):
        return {
            "data": {"client_id": "test-client", "hostname": "test"},
            "received_at": received_at.isoformat(),
        }

    def test_mysql_metrics_are_limited_per_client_but_clients_update_each_time(self):
        start = datetime(2026, 1, 1)
        for seconds in (0, 59, 60):
            self.handler.on_monitor(self.event(start + timedelta(seconds=seconds)))

        self.assertEqual(self.metrics.insert.call_count, 2)
        self.assertEqual(self.clients.upsert_monitor.call_count, 3)
        self.assertEqual(self.file_writer.call_count, 3)

    def test_zero_interval_disables_mysql_metrics_only(self):
        self.environment.stop()
        self.environment = patch.dict(os.environ, {"METRICS_DB_INTERVAL_SEC": "0"})
        self.environment.start()
        handler = DbEventHandler(clients=self.clients, metrics=self.metrics)

        for seconds in (0, 60):
            handler.on_monitor(
                self.event(datetime(2026, 1, 1) + timedelta(seconds=seconds))
            )

        self.metrics.insert.assert_not_called()
        self.assertEqual(self.clients.upsert_monitor.call_count, 2)

    def test_metrics_line_formats_gigabytes_and_free_disk_percent(self):
        line = monitoring_service._format_metrics_line({
            "client_id": "test-client",
            "cpu_usage": 12.345,
            "ram_used": 8_000_000_000,
            "ram_total": 16_000_000_000,
            "ram_usage": 50,
            "disk_free": 300_000_000_000,
            "disk_total": 500_000_000_000,
            "uptime_seconds": 3600,
        })

        self.assertIn("cpu=12.35%", line)
        self.assertIn("ram=8.00/16.00 GB (50.00%)", line)
        self.assertIn("disk_free=300.00 GB (60.00% free)", line)
        self.assertIn("uptime=3600s", line)


if __name__ == "__main__":
    unittest.main()