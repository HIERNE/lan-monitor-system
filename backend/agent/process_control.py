"""Restricted process inventory and termination for the interactive Agent user."""

from __future__ import annotations

import importlib
import json
import os
import platform
from collections.abc import Iterable
from typing import Protocol, cast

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
    "applicationframehost.exe",
    "backgroundtaskhost.exe",
    "runtimebroker.exe",
    "searchhost.exe",
    "searchapp.exe",
    "shellexperiencehost.exe",
    "sihost.exe",
    "smartscreen.exe",
    "startmenuexperiencehost.exe",
    "taskhostw.exe",
    "textinputhost.exe",
    "useroobebroker.exe",
    "widgets.exe",
    "widgetservice.exe",
    "dock",
    "finder",
    "loginwindow",
    "windowserver",
    "systemuiserver",
    "controlcenter",
    "notificationcenter",
    "system events",
    "init",
    "launchd",
})
MAX_LISTED_PROCESSES = 200
MAX_PROCESS_RESULT_BYTES = 24 * 1024
MAX_TERMINATION_GROUP_PIDS = 64


class ProcessControlError(Exception):
    """A requested process operation could not safely be completed."""


class _MacApplication(Protocol):
    def activationPolicy(self) -> int: ...

    def processIdentifier(self) -> int: ...

    def localizedName(self) -> str | None: ...


class _MacWorkspace(Protocol):
    def runningApplications(self) -> Iterable[_MacApplication]: ...


class _MacWorkspaceProvider(Protocol):
    @staticmethod
    def sharedWorkspace() -> _MacWorkspace: ...


class _AppKitModule(Protocol):
    NSApplicationActivationPolicyRegular: int
    NSWorkspace: _MacWorkspaceProvider


def list_user_processes() -> list[dict]:
    current_user = _current_username()
    visible_apps = _visible_application_processes()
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
                or (visible_apps is not None and pid not in visible_apps)
            ):
                continue
            entry = {
                "pid": pid,
                "name": name[:260],
                "status": str(info.get("status") or "unknown")[:32],
            }
            if visible_apps is not None:
                entry["window_title"] = visible_apps[pid][:180]
            processes.append(entry)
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
        visible_apps = _visible_application_processes()
        if visible_apps is not None and pid not in visible_apps:
            raise ProcessControlError("Chỉ được kết thúc ứng dụng đang mở trên Agent")

        process.terminate()
        process.wait(timeout=5)
    except psutil.NoSuchProcess as exc:
        raise ProcessControlError("Tiến trình không còn tồn tại") from exc
    except psutil.AccessDenied as exc:
        raise ProcessControlError("Agent không có quyền kết thúc tiến trình này") from exc
    except psutil.TimeoutExpired as exc:
        raise ProcessControlError("Tiến trình chưa kết thúc sau 5 giây") from exc

    return f"Đã kết thúc {name} (PID {pid})"


def terminate_user_process_group(pids: list[int], expected_name: str) -> str:
    if (
        not isinstance(pids, list)
        or not pids
        or len(pids) > MAX_TERMINATION_GROUP_PIDS
        or any(isinstance(pid, bool) or not isinstance(pid, int) or pid < 5 for pid in pids)
        or len(set(pids)) != len(pids)
    ):
        raise ProcessControlError("Danh sách PID không hợp lệ")
    if not isinstance(expected_name, str) or not expected_name.strip():
        raise ProcessControlError("Tên tiến trình không hợp lệ")

    try:
        current = psutil.Process()
        current_user = current.username()
        visible_apps = _visible_application_processes()
        targets = []
        for pid in pids:
            if pid == os.getpid() or pid == current.pid:
                raise ProcessControlError("Không thể kết thúc chính Agent")
            process = psutil.Process(pid)
            name = process.name()
            if name.casefold() == "lanmonitoragent.exe" or name.casefold() in PROTECTED_PROCESS_NAMES:
                raise ProcessControlError(f"Không cho phép kết thúc tiến trình hệ thống/Agent: {name}")
            if name.casefold() != expected_name.casefold():
                raise ProcessControlError("Tiến trình đã thay đổi; hãy tải lại danh sách")
            if not _same_user(process.username(), current_user):
                raise ProcessControlError("Chỉ được kết thúc tiến trình của cùng người dùng Agent")
            if visible_apps is not None and pid not in visible_apps:
                raise ProcessControlError("Chỉ được kết thúc ứng dụng đang mở trên Agent")
            targets.append(process)
    except psutil.NoSuchProcess as exc:
        raise ProcessControlError("Một tiến trình ứng dụng không còn tồn tại; hãy tải lại danh sách") from exc
    except psutil.AccessDenied as exc:
        raise ProcessControlError("Agent không có quyền kiểm tra tiến trình ứng dụng") from exc

    requested = 0
    try:
        for process in targets:
            try:
                process.terminate()
                requested += 1
            except psutil.NoSuchProcess:
                continue
        for process in targets:
            try:
                process.wait(timeout=5)
            except psutil.NoSuchProcess:
                continue
    except psutil.AccessDenied as exc:
        raise ProcessControlError(
            f"Đã gửi yêu cầu kết thúc {requested}/{len(targets)} PID nhưng Agent thiếu quyền"
        ) from exc
    except psutil.TimeoutExpired as exc:
        raise ProcessControlError(
            f"Có PID chưa kết thúc sau 5 giây ({requested}/{len(targets)} PID đã được yêu cầu)"
        ) from exc

    return f"Đã yêu cầu kết thúc {requested} tiến trình {expected_name}"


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


def _visible_application_processes() -> dict[int, str] | None:
    if os.name == "nt":
        return _windows_taskbar_processes()
    if platform.system() == "Darwin":
        return _mac_foreground_processes()
    return None


def _windows_taskbar_processes() -> dict[int, str]:

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    get_window_long = user32.GetWindowLongPtrW if hasattr(user32, "GetWindowLongPtrW") else user32.GetWindowLongW
    get_window_long.argtypes = [wintypes.HWND, ctypes.c_int]
    get_window_long.restype = ctypes.c_ssize_t
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    gw_owner = 4
    gwl_exstyle = -20
    ws_ex_toolwindow = 0x00000080
    ws_ex_appwindow = 0x00040000
    windows: dict[int, str] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect_window(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True

        extended_style = get_window_long(hwnd, gwl_exstyle)
        if extended_style & ws_ex_toolwindow:
            return True
        if user32.GetWindow(hwnd, gw_owner) and not extended_style & ws_ex_appwindow:
            return True

        title_length = user32.GetWindowTextLengthW(hwnd)
        title_buffer = ctypes.create_unicode_buffer(title_length + 1)
        user32.GetWindowTextW(hwnd, title_buffer, len(title_buffer))
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            title = title_buffer.value.strip()
            existing_title = windows.get(pid.value)
            if existing_title is None or (title and not existing_title):
                windows[pid.value] = title
        return True

    if not user32.EnumWindows(collect_window, 0):
        raise ProcessControlError("Không thể đọc danh sách cửa sổ đang mở trên Agent")
    return windows


def _mac_foreground_processes() -> dict[int, str]:
    try:
        appkit = cast(_AppKitModule, importlib.import_module("AppKit"))
    except ImportError as exc:
        raise ProcessControlError(
            "Thiếu pyobjc-framework-Cocoa trên macOS; cài dependency của Agent rồi thử lại"
        ) from exc

    apps = {}
    for application in appkit.NSWorkspace.sharedWorkspace().runningApplications():
        if application.activationPolicy() != appkit.NSApplicationActivationPolicyRegular:
            continue
        pid = application.processIdentifier()
        name = application.localizedName()
        if isinstance(pid, int) and pid > 0 and isinstance(name, str) and name:
            apps[pid] = name
    return apps
