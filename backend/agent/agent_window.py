"""Giao diện cửa sổ Client Agent (Tkinter Canvas bo góc) theo đúng thiết kế NetWatch."""

from __future__ import annotations

import logging
import platform
import time
import tkinter as tk
from typing import Any, Callable, Optional

import psutil

log = logging.getLogger(__name__)


def _format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} ngày")
    if hours or days:
        parts.append(f"{hours} giờ")
    if mins or hours or days:
        parts.append(f"{mins} phút")
    parts.append(f"{secs} giây")
    return " ".join(parts)


def _rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    r: float,
    **kwargs: Any,
) -> int:
    points = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


class ClientAgentWindow:
    """Cửa sổ thẻ trạng thái Client Agent bo góc chuẩn thiết kế NetWatch."""

    def __init__(
        self,
        client_id: str,
        hostname: str,
        server_host: str,
        server_port: int,
        is_connected_fn: Callable[[], bool],
        on_reconnect_fn: Callable[[str, int], None],
        on_exit_fn: Callable[[], None],
        is_autostart_fn: Callable[[], bool],
        on_toggle_autostart_fn: Callable[[], bool],
        collector: Optional[Any] = None,
    ) -> None:
        self.client_id = client_id
        self.hostname = hostname
        self.server_host = server_host
        self.server_port = int(server_port)
        self.is_connected_fn = is_connected_fn
        self.on_reconnect_fn = on_reconnect_fn
        self.on_exit_fn = on_exit_fn
        self.is_autostart_fn = is_autostart_fn
        self.on_toggle_autostart_fn = on_toggle_autostart_fn
        self.collector = collector

        self.remote_session_active = False
        self.status_message = "Đang kết nối..."
        self._root: Optional[tk.Tk] = None
        self._canvas: Optional[tk.Canvas] = None
        self._closed = False

        self._ring_items: dict[str, tuple[float, float, str]] = {}
        self._server_entry: Optional[tk.Entry] = None
        self._autostart_var: Optional[tk.BooleanVar] = None

        psutil.cpu_percent(interval=None)

    def set_remote_session(self, active: bool, _session_id: str = "") -> None:
        self.remote_session_active = active

    def update_status(self, _connected: bool, message: str) -> None:
        self.status_message = message

    def _draw_dynamic(self) -> None:
        c = self._canvas
        if c is None:
            return
        c.delete("dyn")

        connected = self.is_connected_fn()

        # Hero icon (centered at x=240, y=54)
        _rounded_rect(c, 206, 22, 274, 90, 18, fill="#eef2f8", outline="#e2e8f2", width=1, tags="dyn")
        stroke = "#3679e5" if connected else "#8793aa"
        c.create_rectangle(225, 40, 255, 59, outline=stroke, width=2.2, tags="dyn")
        c.create_line(240, 59, 240, 65, fill=stroke, width=2.2, tags="dyn")
        c.create_line(233, 65, 247, 65, fill=stroke, width=2.2, tags="dyn")
        dot_color = "#27bd82" if connected else "#e05161"
        c.create_oval(261, 75, 277, 91, fill=dot_color, outline="#ffffff", width=3, tags="dyn")

        # Status pill (y=104..128)
        if self.remote_session_active:
            pill_bg, pill_fg, pill_txt = "#fff6e6", "#c77c14", "●  ĐANG ĐƯỢC ADMIN GIÁM SÁT"
        elif connected:
            pill_bg, pill_fg, pill_txt = "#eaf9f3", "#199c6b", "●  ĐANG KẾT NỐI TCP SERVER"
        else:
            pill_bg, pill_fg, pill_txt = "#fff0f2", "#d24d5c", "●  MẤT KẾT NỐI TCP SERVER"
        _rounded_rect(c, 145, 104, 335, 128, 12, fill=pill_bg, outline="", tags="dyn")
        c.create_text(240, 116, text=pill_txt, fill=pill_fg, font=("Helvetica", 9, "bold"), tags="dyn")

        # Live CPU / RAM / Disk
        try:
            cpu = float(psutil.cpu_percent(interval=None))
            vm = psutil.virtual_memory()
            ram = float(vm.percent)
            disk_root = "C:\\" if platform.system() == "Windows" else "/"
            disk = float(psutil.disk_usage(disk_root).percent)
            used_gib = vm.used / (1024 ** 3)
            total_gib = vm.total / (1024 ** 3)
            ram_text = f"{used_gib:.1f} GiB / {total_gib:.1f} GiB"
        except Exception:
            cpu = ram = disk = 0.0
            ram_text = "—"

        for key, pct in (("cpu", cpu), ("ram", ram), ("disk", disk)):
            cx, cy, color = self._ring_items[key]
            r = 27
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#e7edf5", width=6, tags="dyn")
            extent = -max(0.0, min(100.0, pct)) * 3.6
            if extent < -0.5:
                c.create_arc(
                    cx - r,
                    cy - r,
                    cx + r,
                    cy + r,
                    start=90,
                    extent=extent,
                    style=tk.ARC,
                    outline=color,
                    width=6,
                    tags="dyn",
                )
            c.create_text(cx, cy - 5, text=str(int(round(pct))), fill="#1b2233", font=("Helvetica", 12, "bold"), tags="dyn")
            c.create_text(cx, cy + 10, text="%", fill="#64748b", font=("Helvetica", 8, "bold"), tags="dyn")

        # Dynamic Uptime + RAM
        uptime_text = _format_duration(int(time.time() - psutil.boot_time()))
        c.create_text(446, 404, text=uptime_text, fill="#1b2233", font=("Helvetica", 10, "bold"), anchor="e", tags="dyn")
        c.create_text(446, 430, text=ram_text, fill="#1b2233", font=("Helvetica", 10, "bold"), anchor="e", tags="dyn")

        # Footer status
        foot_txt = "●  Heartbeat 5s bình thường" if connected else "●  Đang thử kết nối lại..."
        foot_fg = "#199c6b" if connected else "#d24d5c"
        c.create_text(34, 628, text=foot_txt, fill=foot_fg, font=("Helvetica", 9, "bold"), anchor="w", tags="dyn")
        c.create_text(446, 628, text=f"TCP :{self.server_port}", fill="#64748b", font=("Courier", 9, "bold"), anchor="e", tags="dyn")

    def _refresh_loop(self) -> None:
        if self._closed or self._root is None:
            return
        self._draw_dynamic()
        self._root.after(2000, self._refresh_loop)

    def _handle_connect_click(self, _event: Any = None) -> None:
        if self._server_entry is None:
            self.on_reconnect_fn(self.server_host, self.server_port)
            return
        raw = self._server_entry.get().strip()
        if ":" in raw:
            host_part, port_part = raw.rsplit(":", 1)
            host = host_part.strip() or self.server_host
            try:
                port = int(port_part.strip())
            except ValueError:
                port = self.server_port
        else:
            host = raw or self.server_host
            port = self.server_port
        self.server_host = host
        self.server_port = port
        self.on_reconnect_fn(host, port)
        self._draw_dynamic()

    def _handle_autostart_toggle(self) -> None:
        new_state = self.on_toggle_autostart_fn()
        if self._autostart_var is not None:
            self._autostart_var.set(bool(new_state))

    def _handle_minimize(self, _event: Any = None) -> None:
        if self._root is not None:
            self._root.iconify()

    def _handle_quit(self, _event: Any = None) -> None:
        self.stop()
        self.on_exit_fn()

    def run(self) -> None:
        root = tk.Tk()
        self._root = root
        root.title("NetWatch — Client Agent")
        root.geometry("760x760")
        root.minsize(540, 740)
        root.configure(bg="#0b1328")
        root.protocol("WM_DELETE_WINDOW", self._handle_minimize)

        # Topbar
        topbar = tk.Frame(root, bg="#0b1328", padx=28, pady=12)
        topbar.pack(fill=tk.X)
        tk.Label(topbar, text="NetWatch", fg="#ffffff", bg="#0b1328", font=("Helvetica", 15, "bold")).pack(side=tk.LEFT)
        tk.Label(
            topbar,
            text="Client Agent",
            fg="#a9b6d2",
            bg="#152244",
            padx=10,
            pady=4,
            font=("Helvetica", 9, "bold"),
        ).pack(side=tk.RIGHT)

        # Main rounded card canvas (480x655)
        canvas = tk.Canvas(root, width=480, height=655, bg="#0b1328", highlightthickness=0)
        canvas.pack(pady=(2, 6))
        self._canvas = canvas

        # Card body + rounded footer
        _rounded_rect(canvas, 4, 4, 476, 650, 22, fill="#ffffff", outline="#1e2d52", width=1)
        _rounded_rect(canvas, 5, 604, 475, 649, 20, fill="#f7f8fa", outline="")
        canvas.create_rectangle(5, 604, 475, 626, fill="#f7f8fa", outline="")
        canvas.create_line(5, 604, 475, 604, fill="#eceff3")

        # Hostname & subtitle
        canvas.create_text(240, 152, text=self.hostname, fill="#1b2233", font=("Helvetica", 17, "bold"))
        ip_addr = "127.0.0.1"
        if self.collector is not None:
            try:
                ip_addr = self.collector._ip() or ip_addr
            except Exception:
                pass
        canvas.create_text(
            240,
            174,
            text=f"{ip_addr} · {platform.system()} {platform.release()}",
            fill="#818b9d",
            font=("Helvetica", 10),
        )

        # Info box (rounded)
        _rounded_rect(canvas, 32, 194, 448, 250, 10, fill="#f4f7fb", outline="#e8edf4", width=1)
        canvas.create_text(
            48,
            211,
            text="Chế độ Agent thu thập thông tin",
            fill="#2d3648",
            font=("Helvetica", 10, "bold"),
            anchor="w",
        )
        canvas.create_text(
            48,
            231,
            text="Gửi gói tin monitor & heartbeat JSON UTF-8 định kỳ mỗi 5 giây tới cổng TCP Server.",
            fill="#64748b",
            font=("Helvetica", 9),
            anchor="w",
            width=384,
        )

        # 3 rings positions + vertical dividers
        self._ring_items = {
            "cpu": (106, 296, "#397ce4"),
            "ram": (240, 296, "#7559dd"),
            "disk": (374, 296, "#1ba4bc"),
        }
        canvas.create_text(106, 339, text="CPU", fill="#64748b", font=("Helvetica", 9, "bold"))
        canvas.create_text(240, 339, text="RAM", fill="#64748b", font=("Helvetica", 9, "bold"))
        canvas.create_text(374, 339, text="Ổ đĩa", fill="#64748b", font=("Helvetica", 9, "bold"))
        canvas.create_line(173, 270, 173, 344, fill="#edf0f4")
        canvas.create_line(307, 270, 307, 344, fill="#edf0f4")

        # Divider + static key-value rows
        canvas.create_line(32, 360, 448, 360, fill="#edf0f3")
        canvas.create_text(34, 378, text="Client ID (MAC)", fill="#64748b", font=("Helvetica", 10), anchor="w")
        canvas.create_text(446, 378, text=self.client_id, fill="#1b2233", font=("Helvetica", 10, "bold"), anchor="e")
        canvas.create_text(34, 404, text="Uptime", fill="#64748b", font=("Helvetica", 10), anchor="w")
        canvas.create_text(34, 430, text="Bộ nhớ RAM", fill="#64748b", font=("Helvetica", 10), anchor="w")

        canvas.create_line(32, 448, 448, 448, fill="#edf0f3")
        canvas.create_text(34, 470, text="Server TCP", fill="#64748b", font=("Helvetica", 10), anchor="w")

        # Server TCP entry embedded cleanly on canvas
        self._server_entry = tk.Entry(
            canvas,
            bg="#f7f8fa",
            fg="#1b2233",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#dbe3ef",
            font=("Courier", 10),
            width=19,
        )
        self._server_entry.insert(0, f"{self.server_host}:{self.server_port}")
        canvas.create_window(446, 470, window=self._server_entry, anchor="e", height=26)

        # Two flat rounded buttons (no macOS Aqua bevel)
        btn1_bg = _rounded_rect(canvas, 32, 502, 234, 538, 9, fill="#f1f6ff", outline="#dbeafe", width=1, tags="btn_connect")
        btn1_txt = canvas.create_text(133, 520, text="↻  Cập nhật & Kết nối", fill="#2d68da", font=("Helvetica", 10, "bold"), tags="btn_connect")
        canvas.tag_bind("btn_connect", "<Button-1>", self._handle_connect_click)
        canvas.tag_bind("btn_connect", "<Enter>", lambda _e: canvas.itemconfigure(btn1_bg, fill="#e4eeff"))
        canvas.tag_bind("btn_connect", "<Leave>", lambda _e: canvas.itemconfigure(btn1_bg, fill="#f1f6ff"))

        btn2_bg = _rounded_rect(canvas, 246, 502, 448, 538, 9, fill="#f1f6ff", outline="#dbeafe", width=1, tags="btn_min")
        canvas.create_text(347, 520, text="Thu gọn chạy nền", fill="#2d68da", font=("Helvetica", 10, "bold"), tags="btn_min")
        canvas.tag_bind("btn_min", "<Button-1>", self._handle_minimize)
        canvas.tag_bind("btn_min", "<Enter>", lambda _e: canvas.itemconfigure(btn2_bg, fill="#e4eeff"))
        canvas.tag_bind("btn_min", "<Leave>", lambda _e: canvas.itemconfigure(btn2_bg, fill="#f1f6ff"))

        # Autostart checkbox & Quit link
        self._autostart_var = tk.BooleanVar(value=self.is_autostart_fn())
        chk = tk.Checkbutton(
            canvas,
            text="Tự khởi động cùng máy",
            variable=self._autostart_var,
            command=self._handle_autostart_toggle,
            bg="#ffffff",
            fg="#64748b",
            activebackground="#ffffff",
            selectcolor="#ffffff",
            font=("Helvetica", 9),
        )
        canvas.create_window(30, 566, window=chk, anchor="w")

        quit_txt = canvas.create_text(446, 566, text="Thoát Agent", fill="#d24d5c", font=("Helvetica", 9, "bold"), anchor="e", tags="btn_quit")
        canvas.tag_bind("btn_quit", "<Button-1>", self._handle_quit)

        # Bottom caption
        tk.Label(
            root,
            text="LAN Monitoring System · Kết nối trực tiếp Raw TCP",
            fg="#73819f",
            bg="#0b1328",
            font=("Helvetica", 9),
        ).pack(pady=(0, 10))

        self._draw_dynamic()
        root.after(200, self._refresh_loop)
        root.mainloop()

    def stop(self) -> None:
        self._closed = True
        if self._root is not None:
            try:
                self._root.quit()
                self._root.destroy()
            except Exception:
                pass
            self._root = None
