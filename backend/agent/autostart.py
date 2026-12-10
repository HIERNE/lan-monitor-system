"""Quản lý tự động khởi chạy Agent cùng hệ điều hành (macOS LaunchAgent & Windows Registry Run)."""

from __future__ import annotations

import logging
import os
import plistlib
import sys
from pathlib import Path
from typing import List

log = logging.getLogger(__name__)

MACOS_LABEL = "vn.lanmonitor.agent"
WINDOWS_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
WINDOWS_VALUE_NAME = "LANMonitorAgent"


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _agent_command() -> List[str]:
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve())]
    python_exe = Path(sys.executable).resolve()
    if sys.platform == "win32" and python_exe.name.lower() == "python.exe":
        pythonw = python_exe.with_name("pythonw.exe")
        if pythonw.exists():
            python_exe = pythonw
    return [str(python_exe), "-m", "backend.agent.main"]


def _macos_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{MACOS_LABEL}.plist"


def is_autostart_enabled() -> bool:
    if sys.platform == "darwin":
        return _macos_plist_path().exists()
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_REG_PATH, 0, winreg.KEY_READ) as key:
                winreg.QueryValueEx(key, WINDOWS_VALUE_NAME)
                return True
        except FileNotFoundError:
            return False
        except OSError as exc:
            log.debug("Không đọc được Registry Run: %s", exc)
            return False
    return False


def enable_autostart() -> bool:
    cmd = _agent_command()
    if sys.platform == "darwin":
        plist_path = _macos_plist_path()
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        log_dir = _project_root() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "Label": MACOS_LABEL,
            "ProgramArguments": cmd,
            "WorkingDirectory": str(_project_root()),
            "RunAtLoad": True,
            "KeepAlive": False,
            "StandardOutPath": str(log_dir / "agent_launchd.log"),
            "StandardErrorPath": str(log_dir / "agent_launchd.log"),
        }
        with plist_path.open("wb") as fh:
            plistlib.dump(payload, fh)
        log.info("Đã bật tự khởi động macOS LaunchAgent: %s", plist_path)
        return True

    if sys.platform == "win32":
        try:
            import winreg

            command_line = " ".join(f'"{part}"' for part in cmd)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, WINDOWS_REG_PATH) as key:
                winreg.SetValueEx(key, WINDOWS_VALUE_NAME, 0, winreg.REG_SZ, command_line)
            log.info("Đã bật tự khởi động Windows Registry Run: %s", command_line)
            return True
        except OSError as exc:
            log.warning("Không thể ghi Windows Registry Run: %s", exc)
            return False

    log.info("Tự khởi động chưa hỗ trợ trên nền tảng %s", sys.platform)
    return False


def disable_autostart() -> bool:
    if sys.platform == "darwin":
        plist_path = _macos_plist_path()
        if plist_path.exists():
            plist_path.unlink()
        log.info("Đã tắt tự khởi động macOS LaunchAgent")
        return True

    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, WINDOWS_VALUE_NAME)
        except FileNotFoundError:
            pass
        except OSError as exc:
            log.warning("Không thể xóa Windows Registry Run: %s", exc)
            return False
        log.info("Đã tắt tự khởi động Windows Registry Run")
        return True

    return False


def toggle_autostart() -> bool:
    """Đảo trạng thái tự khởi động, trả về trạng thái mới."""
    if is_autostart_enabled():
        disable_autostart()
        return False
    enable_autostart()
    return is_autostart_enabled()


def ensure_autostart_default() -> None:
    """Tự đăng ký khởi động cùng hệ thống nếu chưa tắt qua AGENT_AUTOSTART=false."""
    flag = os.getenv("AGENT_AUTOSTART", "true").strip().lower()
    if flag in {"0", "false", "no", "off"}:
        return
    if not is_autostart_enabled():
        enable_autostart()
