"""Kết nối MySQL bằng connection pool (TV4).

Handler của Server được gọi từ nhiều thread Agent cùng lúc, nên mỗi lần
truy vấn mượn một kết nối từ pool rồi trả lại. Cấu hình lấy từ .env:
DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME (và DB_POOL_SIZE tùy chọn).

Cách dùng:
    from backend.database.db_connection import transaction, query_all

    with transaction() as cur:           # tự commit, lỗi thì rollback
        cur.execute("INSERT ... VALUES (%s)", (value,))

    rows = query_all("SELECT * FROM clients WHERE status = %s", ("Online",))
"""

from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Sequence

import mysql.connector
from mysql.connector import pooling

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DbConfig:
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "root"
    password: str = ""
    database: str = "lan_monitor"
    pool_size: int = 10

    @staticmethod
    def from_env(env: dict[str, str] | None = None) -> "DbConfig":
        source = os.environ if env is None else env
        return DbConfig(
            host=source.get("DB_HOST", "127.0.0.1").strip() or "127.0.0.1",
            port=int(source.get("DB_PORT", "3306")),
            user=source.get("DB_USER", "root").strip() or "root",
            password=source.get("DB_PASSWORD", ""),
            database=source.get("DB_NAME", "lan_monitor").strip() or "lan_monitor",
            pool_size=int(source.get("DB_POOL_SIZE", "10")),
        )


_pool: pooling.MySQLConnectionPool | None = None
_pool_lock = threading.Lock()


def _load_env() -> None:
    """Đọc .env nếu chưa có biến môi trường (dùng lại hàm của Server Core)."""
    from backend.server.main import PROJECT_ROOT, load_env_file

    load_env_file(PROJECT_ROOT / ".env")


def get_pool() -> pooling.MySQLConnectionPool:
    global _pool
    with _pool_lock:
        if _pool is None:
            _load_env()
            cfg = DbConfig.from_env()
            _pool = pooling.MySQLConnectionPool(
                pool_name="lan_monitor_pool",
                pool_size=cfg.pool_size,
                host=cfg.host,
                port=cfg.port,
                user=cfg.user,
                password=cfg.password,
                database=cfg.database,
                charset="utf8mb4",
                time_zone="+00:00",  # mọi DATETIME đều là UTC
                autocommit=False,
            )
            log.info("đã tạo pool MySQL %s@%s:%s/%s", cfg.user, cfg.host, cfg.port, cfg.database)
        return _pool


def reset_pool() -> None:
    """Dùng trong test: bỏ pool cũ để lần sau đọc lại cấu hình."""
    global _pool
    with _pool_lock:
        _pool = None


def _borrow(pool: pooling.MySQLConnectionPool, wait_sec: float = 5.0) -> Any:
    """Lấy kết nối từ pool; pool đầy thì chờ tối đa wait_sec thay vì báo lỗi ngay."""
    deadline = time.monotonic() + wait_sec
    while True:
        try:
            return pool.get_connection()
        except pooling.PoolError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


@contextmanager
def connection() -> Iterator[Any]:
    """Mượn một kết nối; luôn trả lại pool khi xong."""
    conn = _borrow(get_pool())
    try:
        yield conn
    finally:
        conn.close()  # với pool, close() = trả về pool


@contextmanager
def transaction(dictionary: bool = False) -> Iterator[Any]:
    """Một transaction: thành công thì commit, có lỗi thì rollback rồi ném lại."""
    with connection() as conn:
        cur = conn.cursor(dictionary=dictionary)
        try:
            yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def query_all(sql: str, params: Sequence[Any] = ()) -> list[dict]:
    """SELECT nhiều dòng, trả về list dict."""
    with connection() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(sql, tuple(params))
            return cur.fetchall()
        finally:
            cur.close()


def query_one(sql: str, params: Sequence[Any] = ()) -> dict | None:
    rows = query_all(sql, params)
    return rows[0] if rows else None


def ping() -> bool:
    """True nếu MySQL trả lời; dùng cho GET /api/health."""
    try:
        with connection() as conn:
            conn.ping(reconnect=False)
        return True
    except mysql.connector.Error as exc:
        log.error("MySQL không khả dụng: %s", exc)
        return False
