# Hướng dẫn cài đặt & vận hành NetWatch (Server, Admin Desktop & Client Agent)

Tài liệu hướng dẫn cài đặt từ **Server Core**, **Admin Desktop App (Electron)** đến **Client Agent** trên **Windows** và **macOS**.

---

## 1. Kiến trúc kết nối

| Thành phần | Giao thức | Cổng mặc định | Ghi chú |
|---|---|---|---|
| **Server Core** | TLS TCP + UDP | `9000` (Agent), `9001` (Admin RPC), `9002/UDP` (screen) | Chạy `python -m backend.server.main` |
| **FastAPI (tùy chọn)** | HTTP / WebSocket + TCP + UDP | `8000` (API), `9000` (Agent), `9002/UDP` (screen) | Chế độ giao diện web |
| **Admin Desktop (Electron)** | TLS TCP, JSON theo dòng | `9001` | Kết nối trực tiếp tới Admin RPC |
| **Client Agent (Máy trạm)** | TCP Socket (JSON UTF-8, TLS) | `9000` | Kết nối trực tiếp tới Server |

---

## 2. Cài đặt Server (Máy chủ trung tâm)

### Yêu cầu
- Python `3.10+` (khuyên dùng `3.12`)
- MySQL `8.0+` đã tạo database `lan_monitor`

### Bước 1: Tạo môi trường Python & cài thư viện

**macOS / Linux:**
```bash
python3 -m venv .venv_mac
source .venv_mac/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Bước 2: Cấu hình `.env` trên Server
Copy `.env.example` thành `.env` và chỉnh các biến chính:

```env
# TCP Server lắng nghe Client Agent
TCP_HOST=0.0.0.0
TCP_PORT=9000
AGENT_TOKEN=<chuỗi_token_bí_mật_chung>

# MySQL
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=<user_mysql>
DB_PASSWORD=<mat_khau_mysql>
DB_NAME=lan_monitor

# TLS dùng chung cho Agent TCP và Admin TCP (bắt buộc với backend.server.main)
TCP_TLS_CERTFILE=C:\LanMonitor\certs\server.crt
TCP_TLS_KEYFILE=C:\LanMonitor\certs\server.key

# UDP riêng cho screen frame; chỉ cần mở firewall nếu bật remote screen
REMOTE_SCREEN_UDP_HOST=0.0.0.0
REMOTE_SCREEN_UDP_PORT=9002

# CORS cho FastAPI (không dùng bởi Admin Desktop RPC)
CORS_ORIGINS=http://127.0.0.1:4173,http://localhost:4173
AUTH_COOKIE_SECURE=false
```

> Lưu ý: Nếu chạy MySQL cục bộ cổng `3307` trên macOS, đặt `DB_PORT=3307`.
>
> Certificate Server phải có SAN chứa IP/DNS mà Admin Desktop và Agent sẽ dùng. Đặt CA public tương ứng vào `certs/ca.crt` trước khi đóng gói Desktop. Không phân phối private key.

### Bước 3: Khởi động Server Core
```bash
python -m backend.server.main
```
Lệnh này mở TLS TCP `9000` cho Agent, TLS TCP `9001` cho Admin Desktop và UDP `9002` cho screen frame. Remote screen cần mở thêm UDP `9002` trên firewall mạng LAN; đăng nhập, lệnh, telemetry và file vẫn qua TCP/TLS.

Trên Windows Server thuộc mạng riêng, quản trị viên có thể cho phép riêng UDP `9002` từ LAN:
```powershell
New-NetFirewallRule -DisplayName "LAN Monitor Remote Screen UDP 9002" `
    -Direction Inbound -Action Allow -Protocol UDP -LocalPort 9002 `
    -RemoteAddress LocalSubnet -Profile Private
```

### Chế độ giao diện web (thay cho Server Core)

Nếu dùng giao diện web qua REST API/WebSocket, chạy lệnh sau thay cho `python -m backend.server.main`:
```bash
python -m uvicorn backend.api.main:app --host 0.0.0.0 --port 8000
```
Chế độ này mở API `8000`, Agent TCP `9000` và screen UDP `9002`; không mở Admin TCP `9001`, nên không dùng thay cho Server Core khi chạy Electron Desktop. Không chạy đồng thời hai chế độ vì cả hai cùng chiếm cổng Agent TCP `9000`.

Kiểm tra API khi đã bật:
```bash
curl http://127.0.0.1:8000/api/health
```
Kết quả trả về `{"status":"ok","database":true,"tcp_port":9000,...}` là đạt.

---

## 3. Cài đặt Admin Desktop App (Electron)

### Yêu cầu
- Node.js `18+` (macOS 12.x dùng `electron@32.3.3` đã cấu hình sẵn trong `frontend/package.json`)

### Chạy ứng dụng Desktop
```bash
cd frontend
npm install
npm run desktop
```
- Mặc định app kết nối TLS tới `127.0.0.1:9001`. Nếu Server ở máy khác, nhập `<IP_SERVER>:9001` trong **Cài đặt**; certificate phải có SAN khớp IP/DNS đó và app phải có CA public tương ứng tại `certs/ca.crt`.
- Để đóng gói bộ cài Windows (`.exe` NSIS):
  ```bash
  cd frontend
  npm run desktop:windows
  ```
  File xuất ra nằm trong `frontend/release/`.

---

## 4. Cài đặt & Đóng gói Client Agent (Máy trạm)

### Cách A: Chạy trực tiếp từ mã nguồn
Trên máy trạm (đã cài Python & `pip install -r requirements.txt`), cấu hình `.env` hoặc truyền trực tiếp tham số:

```bash
python -m backend.agent.main --host <IP_SERVER> --port 9000 --token <AGENT_TOKEN>
```
Nếu có bật TLS trên Server:
```bash
python -m backend.agent.main --host <IP_SERVER> --port 9000 --token <AGENT_TOKEN> --server-ca-file certs/ca.crt --remote-access
```

### Cách B: Đóng gói file cài đặt cho **Windows** (`.exe`)
Chạy trên máy Windows:
```cmd
backend\agent\build_windows.cmd
```
- Kết quả: `dist\LANMonitorAgent.exe` (chạy không cần cài Python trên máy trạm).
- Đặt file `.env` (chứa `SERVER_HOST`, `SERVER_PORT=9000`, `AGENT_TOKEN`) cùng thư mục với `LANMonitorAgent.exe` trước khi mở.

### Cách C: Đóng gói file cài đặt cho **macOS** (`.app` & `.dmg`)
Chạy trên máy macOS:
```bash
./backend/agent/build_macos.sh
```
- Kết quả:
  - `dist/LANMonitorAgent.app`
  - `dist/LANMonitorAgent.dmg` (kéo `LANMonitorAgent.app` vào `Applications` để cài)
- Đảm bảo `.env` cấu hình đúng `SERVER_HOST=<IP_SERVER>`, `SERVER_PORT=9000`, `AGENT_TOKEN=<TOKEN>`.

---

## 5. Vận hành & Tự khởi động trên Client

- **Giao diện trên Client**: Agent chạy dưới dạng icon trên **System Tray** (Windows) / **Menu Bar** (macOS).
- **Kết nối nhanh**: Chuột phải icon tray → chọn **Thử kết nối lại ngay (MOD-1.2.2)**.
- **Tự kết nối lại khi rớt mạng**: Tự động thử lại mỗi `5 giây`.
- **Tự khởi động khi tắt máy bật lại**:
  - Agent tự đăng ký khởi động cùng hệ điều hành ngay lần chạy đầu:
    - **macOS**: tạo `~/Library/LaunchAgents/vn.lanmonitor.agent.plist`.
    - **Windows**: ghi `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\LANMonitorAgent`.
  - Có thể bật/tắt nhanh ngay trong menu tray: **Tự khởi động cùng máy**.
  - Hoặc chạy kèm cờ `--no-autostart` (hoặc `AGENT_AUTOSTART=false` trong `.env`) nếu không muốn tự khởi động.
