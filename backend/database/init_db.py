"""Tạo bảng MySQL từ schema.sql (TV4).

    python -m backend.database.init_db           # tạo bảng nếu chưa có
    python -m backend.database.init_db --reset   # XÓA rồi tạo lại (mất dữ liệu)
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from backend.database.db_connection import transaction

log = logging.getLogger(__name__)
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
TABLES_DROP_ORDER = ("commands", "client_metrics", "clients")  # con trước, cha sau


def split_statements(sql_text: str) -> list[str]:
    """Bỏ dòng chú thích '--' rồi tách theo dấu ';'."""
    lines = [ln for ln in sql_text.splitlines() if not ln.strip().startswith("--")]
    return [part.strip() for part in "\n".join(lines).split(";") if part.strip()]


def init_db(reset: bool = False) -> int:
    statements = split_statements(SCHEMA_PATH.read_text(encoding="utf-8"))
    with transaction() as cur:
        if reset:
            for table in TABLES_DROP_ORDER:
                cur.execute(f"DROP TABLE IF EXISTS {table}")
            log.warning("đã xóa các bảng cũ")
        for statement in statements:
            cur.execute(statement)
    log.info("đã chạy %s câu lệnh trong schema.sql", len(statements))
    return len(statements)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Khởi tạo bảng MySQL")
    parser.add_argument("--reset", action="store_true", help="xóa bảng cũ rồi tạo lại")
    args = parser.parse_args()
    if args.reset and input("Gõ 'yes' để XÓA toàn bộ dữ liệu: ").strip().lower() != "yes":
        print("Đã hủy.")
        return
    count = init_db(reset=args.reset)
    print(f"Xong: {count} câu lệnh đã chạy.")


if __name__ == "__main__":
    main()
