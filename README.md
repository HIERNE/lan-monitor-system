Hệ thống giám sát máy tính trong mạng LAN

Server Core (thành viên 3) nhận nhiều Agent qua TCP, tách JSON theo dấu xuống dòng và giữ ánh xạ client_id → socket.

Cài đặt
bash
pip install -r requirements.txt

requirements.txt cần có psutil>=5.9 (Agent dùng để đọc CPU, RAM, ổ đĩa, mạng).

Chạy TCP Server

Từ thư mục gốc dự án:

bash
python -m backend.server.main

Cấu hình nằm trong .env (mẫu: .env.example). METRICS_DB_INTERVAL_SEC giới hạn tần suất ghi lịch sử metrics vào MySQL theo từng client (mặc định 60 giây; 0 để tắt). Mặc định lắng nghe 0.0.0.0:9000. Agent trong LAN kết nối bằng IP máy chạy server, không dùng 0.0.0.0.

Hợp đồng với các thành viên khác

Agent (TV1, TV2) gửi UTF-8, mỗi thông điệp một dòng. Dưới đây là bộ tối thiểu theo hợp đồng của Server; Agent gửi thêm các trường tài nguyên (CPU, RAM, ổ đĩa, IP, MAC, uptime...). Đặc tả đầy đủ từng trường, ví dụ và các điểm còn cần chốt nằm trong protocol/messages.md.

json
{"type": "monitor", "data": {"client_id": "agent-pc-001", "hostname": "PC-01"}}
{"type": "heartbeat", "data": {"client_id": "agent-pc-001"}}
{"type": "command_result", "data": {"client_id": "agent-pc-001", "command_id": "cmd-1", "status": "SUCCESS"}}

Quy ước chung:

status viết HOA (SUCCESS, FAILED).
Lệnh Server gửi xuống Agent dùng khóa parameter (không phải params).
received_at do Server tự gán, Agent không gửi.

TV4 nhận dữ liệu đã kiểm tra bằng runtime.clients.set_event_handler(...). Các hàm cần cài: on_monitor, on_heartbeat, on_command_result, on_client_connected, on_client_disconnected, on_client_timeout. received_at là giờ UTC của server, dùng để ghi last_seen.

TV4 gửi lệnh tới Agent đang Online bằng runtime.commands.send_command(client_id=..., command_id=..., command_type="PING_TEST", parameter={}). Các lệnh quản lý tiến trình có xác thực bằng PROCESS_CONTROL_TOKEN; chi tiết ở phần demo nhiều máy.

Agent thu thập dữ liệu (TV1)

Chạy thử riêng phần thu thập và đóng gói gói tin, không cần Server:

bash
python -m backend.agent.system_info --count 3 --interval 2 --server-host <IP máy chạy Server>

--server-host giúp Agent chọn đúng card mạng trong LAN. Các file chính:

File	Nội dung
backend/agent/system_info.py	Thu thập CPU, RAM, ổ đĩa, IP/MAC, hệ điều hành, uptime; collector.monitor_packet() trả về bytes để sock.sendall
backend/models/message.py	Tạo, kiểm tra, mã hóa, giải mã thông điệp phía Agent
backend/models/client_model.py, metrics_model.py, command_model.py	Các lớp Model
docs/ipo_tv1_hau.md	Mô tả IPO từng module
Kiểm tra phần Server Core
bash
python -m unittest backend.tests.unit.test_message_parser backend.tests.integration.test_tcp_connection
Kiểm tra phần Agent (TV1)
bash
python -m unittest backend.tests.unit.test_message_protocol backend.tests.unit.test_system_info backend.tests.unit.test_models backend.tests.integration.test_agent_packets_tcp
Chạy toàn bộ test
bash
python -m unittest discover -v

## Chạy demo nhiều máy trong LAN

Một máy làm Server: chạy MySQL, FastAPI + TCP Server và (nếu muốn) dashboard. Các máy được phép giám sát chạy Agent. Máy quản trị có thể mở giao diện bằng trình duyệt hoặc cài desktop console.

1. Tạo `.env` từ `.env.example`, cấu hình MySQL và đặt `TCP_HOST=0.0.0.0`. Chỉ mở TCP 9000 và API 8000 trong Windows Firewall cho profile Private; không mở MySQL 3306 ra LAN.
2. Tạo token quản lý tiến trình ngẫu nhiên dài ít nhất 32 ký tự và đặt vào `PROCESS_CONTROL_TOKEN` trong `.env`. Tạo token trong PowerShell:

   ```powershell
   $bytes = New-Object byte[] 32
   $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
   $rng.GetBytes($bytes)
   $token = ([System.BitConverter]::ToString($bytes)).Replace('-', '').ToLowerInvariant()
   $rng.Dispose()
   $token
   ```

   Để trống thì lệnh liệt kê/kết thúc tiến trình bị vô hiệu hóa. Không commit `.env`.
3. Chạy `python -m backend.database.init_db`, sau đó `python -m uvicorn backend.api.main:app --host 0.0.0.0 --port 8000`.
4. Trên máy Agent, chạy `LANMonitorAgent.exe --server-host <IP-LAN-của-Server> --server-port 9000`. Từ máy quản trị, mở `http://<IP-LAN-của-Server>:5173` hoặc cài desktop console và đặt URL backend trong mục **Máy chủ**.
5. Chỉ thử với máy và ứng dụng bạn được phép quản trị. Agent chỉ liệt kê tiến trình của cùng người dùng, bỏ qua một số tiến trình hệ thống và chính nó. Kết thúc tiến trình là thao tác tức thời, ứng dụng có thể mất dữ liệu chưa lưu.

Nếu mở dashboard bằng máy khác, bổ sung origin chính xác vào `CORS_ORIGINS` trong `.env` rồi khởi động lại backend. Trên mạng không tin cậy cần HTTPS/TLS và xác thực bổ sung; bản demo này chỉ dành cho LAN được kiểm soát.

## Tạo app Windows

### Agent trên máy trạm

Trên Windows, từ thư mục gốc repo chạy:

```powershell
.\backend\agent\build_windows.cmd
```

File tạo ra: `dist\LANMonitorAgent.exe`. Chạy file với `--server-host <IP-Server>`; Agent dùng system tray. Chạy Agent dưới tài khoản người dùng cần giám sát, không chạy nâng quyền Administrator nếu không cần.

### Desktop console

```powershell
cd frontend
npm.cmd ci
npm.cmd run desktop:windows
```

Installer NSIS nằm trong `frontend\release`. Mở app, vào **Máy chủ**, nhập URL API của máy Server (ví dụ `http://192.168.1.10:8000`). Thư mục `release` và các file `.env` là cấu hình/output cục bộ, không đưa lên GitHub. Desktop console không chứa backend hay MySQL; Server vẫn phải chạy riêng. Bản build chưa ký mã, nên Windows SmartScreen có thể cảnh báo; chỉ chạy file bạn tự build hoặc tin cậy.

### Kiểm thử trước khi nộp

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
cd frontend
npm.cmd ci
npm.cmd run build
```

Để thử taskkill end-to-end, cài Agent trên một máy thử nghiệm, tạo một ứng dụng không quan trọng của cùng user, mở **Chi tiết máy trạm → Quản lý tiến trình**, nhập `PROCESS_CONTROL_TOKEN`, tải danh sách, chọn tiến trình và xác nhận. Lịch sử lệnh được lưu trong bảng `commands`.
