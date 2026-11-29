"""Bảng client_metrics: lịch sử CPU/RAM/ổ đĩa, chỉ thêm mới (TV4)."""

from __future__ import annotations

from datetime import datetime

from backend.database.db_connection import query_all, query_one
from backend.repositories.utils import parse_ts, to_float, to_int

MAX_LIMIT = 500


class MetricsRepository:
    def insert(self, cur, data: dict, received_at: datetime) -> None:
        collected_at = parse_ts(data.get("collected_at")) or received_at
        cur.execute(
            """
            INSERT INTO client_metrics
                (client_id, cpu_usage, ram_used, ram_free, ram_usage,
                 disk_used, disk_free, disk_usage, uptime_seconds,
                 collected_at, received_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                data["client_id"],
                to_float(data.get("cpu_usage")),
                to_int(data.get("ram_used")),
                to_int(data.get("ram_free")),
                to_float(data.get("ram_usage")),
                to_int(data.get("disk_used")),
                to_int(data.get("disk_free")),
                to_float(data.get("disk_usage")),
                to_int(data.get("uptime_seconds")),
                collected_at,
                received_at,
            ),
        )

    def list_for_client(self, client_id: str, limit: int = 100) -> list[dict]:
        """Mẫu mới nhất trước; giới hạn 1..MAX_LIMIT."""
        limit = max(1, min(int(limit), MAX_LIMIT))
        return query_all(
            "SELECT * FROM client_metrics WHERE client_id = %s "
            "ORDER BY collected_at DESC, metric_id DESC LIMIT %s",
            (client_id, limit),
        )

    def latest(self, client_id: str) -> dict | None:
        rows = self.list_for_client(client_id, 1)
        return rows[0] if rows else None

    def count_for_client(self, client_id: str) -> int:
        row = query_one(
            "SELECT COUNT(*) AS n FROM client_metrics WHERE client_id = %s", (client_id,)
        )
        return int(row["n"]) if row else 0
