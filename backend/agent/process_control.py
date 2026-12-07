"""Restricted process inventory and termination for the interactive Agent user."""

from __future__ import annotations

import json
import os

import psutil

PROTECTED_PROCESS_NAMES = frozenset({
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "winlogon.exe",
    "svchost.exe",
    "lanmonitoragent.exe",
    "dwm.exe",
    "fontdrvhost.exe",
    "explorer.exe",
    "init",
    "launchd",
})
MAX_LISTED_PROCESSES = 200
MAX_PROCESS_RESULT_BYTES = 24 * 1024


class ProcessControlError(Exception):
    """A requested process operation could not safely be completed."""


def list_user_processes() -> list[dict]:
    current_user = _current_username()
    processes = []
    for process in psutil.process_iter(["pid", "name", "username", "status"]):
        try:
            info = process.info
            pid = info.get("pid")
            name = info.get("name")
            if (
                not isinstance(pid, int)
                or pid < 5
                or pid == os.getpid()
                or not isinstance(name, str)
                or name.casefold() in PROTECTED_PROCESS_NAMES
                or not _same_user(info.get("username"), current_user)
            ):
                continue
            processes.append({
                "pid": pid,
                "name": name[:260],
                "status": str(info.get("status") or "unknown")[:32],
            })
        except (psutil.Error, OSError):
            continue
        if len(processes) >= MAX_LISTED_PROCESSES:
            break
    processes.sort(key=lambda item: (item["name"].casefold(), item["pid"]))
    while processes and len(
        json.dumps({"processes": processes}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ) > MAX_PROCESS_RESULT_BYTES:
        processes.pop()
    return processes


def terminate_user_process(pid: int, expected_name: str) -> str:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid < 5:
        raise ProcessControlError("PID không hợp lệ hoặc thuộc tiến trình hệ thống")
    if not isinstance(expected_name, str) or not expected_name.strip():
        raise ProcessControlError("Tên tiến trình không hợp lệ")

    try:
        current = psutil.Process()
        if pid == os.getpid() or pid == current.pid:
            raise ProcessControlError("Không thể kết thúc chính Agent")

        process = psutil.Process(pid)
        name = process.name()
        if name.casefold() == "lanmonitoragent.exe":
            raise ProcessControlError("Không cho phép kết thúc Agent")
        if name.casefold() in PROTECTED_PROCESS_NAMES:
            raise ProcessControlError("Không cho phép kết thúc tiến trình hệ thống")
        if name.casefold() != expected_name.casefold():
            raise ProcessControlError("Tiến trình đã thay đổi; hãy tải lại danh sách")
        if not _same_user(process.username(), current.username()):
            raise ProcessControlError("Chỉ được kết thúc tiến trình của cùng người dùng Agent")

        process.terminate()
        process.wait(timeout=5)
    except psutil.NoSuchProcess as exc:
        raise ProcessControlError("Tiến trình không còn tồn tại") from exc
    except psutil.AccessDenied as exc:
        raise ProcessControlError("Agent không có quyền kết thúc tiến trình này") from exc
    except psutil.TimeoutExpired as exc:
        raise ProcessControlError("Tiến trình chưa kết thúc sau 5 giây") from exc

    return f"Đã kết thúc {name} (PID {pid})"


def _current_username() -> str:
    try:
        return psutil.Process().username()
    except psutil.Error as exc:
        raise ProcessControlError("Không xác định được người dùng đang chạy Agent") from exc


def _same_user(candidate: object, current: str) -> bool:
    if not isinstance(candidate, str):
        return False
    candidate_name = candidate.replace("/", "\\")
    current_name = current.replace("/", "\\")
    return candidate_name.casefold() == current_name.casefold()
