"""Bảng clients: thông tin hiện tại và trạng thái Online/Offline (TV4).

Các hàm ghi nhận `cur` để nhiều bước dùng chung một transaction.
Các hàm đọc tự mượn kết nối từ pool.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from backend.database.db_connection import query_all, query_one, transaction
from backend.repositories.utils import parse_ts, to_int, to_text, utcnow

ONLINE = "Online"
OFFLINE = "Offline"


class ClientRepository:
    def get_status(self, cur, client_id: str) -> str | None:
        cur.execute("SELECT status FROM clients WHERE client_id = %s", (client_id,))
        row = cur.fetchone()
        return row[0] if row else None

    def upsert_monitor(self, cur, data: dict, received_at: datetime) -> None:
        """Máy mới thì INSERT, đã có thì UPDATE; trường Agent không gửi thì giữ giá trị cũ."""
        now = utcnow()
        boot_time = parse_ts(data.get("boot_time"))
        cur.execute(
            """
            INSERT INTO clients
                (client_id, mac_address, hostname, ip_address, network_name, os_name,
                 cpu_name, cpu_cores, cpu_threads, ram_total, disk_total, boot_time,
                 status, first_seen, last_seen, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                mac_address  = COALESCE(VALUES(mac_address), mac_address),
                hostname     = VALUES(hostname),
                ip_address   = COALESCE(VALUES(ip_address), ip_address),
                network_name = COALESCE(VALUES(network_name), network_name),
                os_name      = COALESCE(VALUES(os_name), os_name),
                cpu_name     = COALESCE(VALUES(cpu_name), cpu_name),
                cpu_cores    = COALESCE(VALUES(cpu_cores), cpu_cores),
                cpu_threads  = COALESCE(VALUES(cpu_threads), cpu_threads),
                ram_total    = COALESCE(VALUES(ram_total), ram_total),
                disk_total   = COALESCE(VALUES(disk_total), disk_total),
                boot_time    = COALESCE(VALUES(boot_time), boot_time),
                status       = VALUES(status),
                last_seen    = VALUES(last_seen),
                updated_at   = VALUES(updated_at)
            """,
            (
                data["client_id"],
                to_text(data.get("mac_address"), 32),
                data["hostname"],
                to_text(data.get("ip_address"), 45),
                to_text(data.get("network_name"), 100),
                to_text(data.get("os_name"), 255),
                to_text(data.get("cpu_name"), 255),
                to_int(data.get("cpu_cores")),
                to_int(data.get("cpu_threads")),
                to_int(data.get("ram_total")),
                to_int(data.get("disk_total")),
                boot_time,
                ONLINE,
                received_at,
                received_at,
                now,
            ),
        )

    def touch(self, cur, client_id: str, received_at: datetime) -> bool:
        """Heartbeat: cập nhật last_seen, đặt Online. False nếu máy chưa có trong DB."""
        cur.execute(
            "UPDATE clients SET status = %s, last_seen = %s, updated_at = %s "
            "WHERE client_id = %s",
            (ONLINE, received_at, utcnow(), client_id),
        )
        return cur.rowcount > 0

    def mark_offline(self, cur, client_id: str, last_seen: datetime | None) -> bool:
        """Chỉ đặt Offline nếu DB không có last_seen mới hơn (tránh đè khi Agent vừa kết nối lại)."""
        if last_seen is not None:
            # DB lưu DATETIME(3) (đã làm tròn mili-giây): làm tròn LÊN để không nhỏ hơn giá trị đã lưu
            last_seen = last_seen.replace(microsecond=0) + timedelta(
                milliseconds=(last_seen.microsecond + 999) // 1000)
        cur.execute(
            "UPDATE clients SET status = %s, updated_at = %s "
            "WHERE client_id = %s AND status <> %s "
            "AND (last_seen IS NULL OR %s IS NULL OR last_seen <= %s)",
            (OFFLINE, utcnow(), client_id, OFFLINE, last_seen, last_seen),
        )
        return cur.rowcount > 0

    def mark_all_offline(self) -> int:
        """Gọi khi khởi động: mọi socket cũ đã mất."""
        with transaction() as cur:
            cur.execute(
                "UPDATE clients SET status = %s, updated_at = %s WHERE status <> %s",
                (OFFLINE, utcnow(), OFFLINE),
            )
            return cur.rowcount

    def exists(self, client_id: str) -> bool:
        return query_one("SELECT 1 AS ok FROM clients WHERE client_id = %s", (client_id,)) is not None

    def get(self, client_id: str) -> dict | None:
        return query_one("SELECT * FROM clients WHERE client_id = %s", (client_id,))

    def list_all(self, status: str | None = None) -> list[dict]:
        if status:
            return query_all(
                "SELECT * FROM clients WHERE status = %s ORDER BY hostname", (status,)
            )
        return query_all("SELECT * FROM clients ORDER BY hostname")

    def count_by_status(self) -> dict[str, int]:
        rows = query_all("SELECT status, COUNT(*) AS n FROM clients GROUP BY status")
        counts = {ONLINE: 0, OFFLINE: 0}
        counts.update({row["status"]: int(row["n"]) for row in rows})
        return counts
