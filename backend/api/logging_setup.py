"""Cấu hình log cho tiến trình API + TCP Server (TV4).

- Màn hình: chỉ các dòng chính (khởi động, Agent kết nối/ngắt, Offline, lỗi).
  Các dòng INFO lặp lại từng kết nối hoặc từng request API chỉ ghi vào file.
- File: logs/lan_monitor.log, tự xoay vòng khi đầy nên không phình mãi.
  Tối đa khoảng LOG_FILE_MAX_MB x (LOG_BACKUP_COUNT + 1) = 5MB x 6 = 30MB.

Biến môi trường (đều tùy chọn):
    LOG_LEVEL=INFO          mức log của file và màn hình
    LOG_DIR=logs            thư mục chứa file log
    LOG_FILE_MAX_MB=5       dung lượng mỗi file
    LOG_BACKUP_COUNT=5      số file cũ giữ lại
    LOG_TO_FILE=1           đặt 0 để tắt ghi file
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Chỉ ghi file, không in INFO của các nguồn này ra màn hình.
QUIET_ON_CONSOLE = ("backend.server.client_handler", "uvicorn.access")
_MARK = "_lan_monitor_handler"


class _ConsoleFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:
            return True
        if record.name == "backend.server.client_manager" and record.levelno == logging.DEBUG:
            return False
        return not record.name.startswith(QUIET_ON_CONSOLE)


def setup_logging(project_root: Path) -> Path | None:
    """Gọi một lần khi khởi động; gọi lại không tạo handler trùng. Trả về đường dẫn file log."""
    level = getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
    root = logging.getLogger()
    shutdown_logging()
    root.setLevel(logging.DEBUG)
    formatter = logging.Formatter(FORMAT)

    console = logging.StreamHandler()
    console.setLevel(level)
    console.setFormatter(formatter)
    console.addFilter(_ConsoleFilter())
    setattr(console, _MARK, True)
    root.addHandler(console)

    log_path: Path | None = None
    if os.environ.get("LOG_TO_FILE", "1") != "0":
        log_dir = Path(os.environ.get("LOG_DIR", "logs"))
        if not log_dir.is_absolute():
            log_dir = project_root / log_dir
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "lan_monitor.log"
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=int(float(os.environ.get("LOG_FILE_MAX_MB", "5")) * 1024 * 1024),
            backupCount=int(os.environ.get("LOG_BACKUP_COUNT", "5")),
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        setattr(file_handler, _MARK, True)
        root.addHandler(file_handler)

    # uvicorn có handler riêng cho access log; cho chảy về root để vào file và bị lọc ở màn hình.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = True
    return log_path


def shutdown_logging() -> None:
    """Gỡ và đóng các handler do setup_logging tạo (cần để Windows nhả file)."""
    root = logging.getLogger()
    for target in (root, logging.getLogger("lan_monitor.metrics")):
        for handler in list(target.handlers):
            if getattr(handler, _MARK, False):
                target.removeHandler(handler)
                handler.close()
