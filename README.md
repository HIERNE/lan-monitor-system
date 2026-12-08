Hệ thống giám sát máy tính trong mạng LAN

Server Core (thành viên 3) nhận nhiều Agent qua TCP, tách JSON theo dấu xuống dòng và giữ ánh xạ client_id → socket.

Cài đặt
bash
pip install -r requirements.txt

requirements.txt cần có psutil>=5.9 (Agent dùng để đọc CPU, RAM, ổ đĩa, mạng).

Chạy TCP Server độc lập (không ghi MySQL)

Từ thư mục gốc dự án:

bash
python -m backend.server.main

Cấu hình nằm trong .env (mẫu: .env.example). Lệnh này chỉ chạy Server Core với LoggingEventHandler, không ghi dữ liệu vào MySQL.

Chạy API + TCP Server có lưu MySQL

Trước tiên khởi tạo/cập nhật schema:

bash
python -m backend.database.init_db

Sau đó chạy:

bash
python -m uvicorn backend.api.main:app --host 0.0.0.0 --port 8000

Lệnh này khởi động API và TCP Server cổng 9000 cùng DbEventHandler để lưu client/metrics vào MySQL. Không chạy đồng thời với `python -m backend.server.main` vì hai tiến trình cùng chiếm cổng TCP 9000. Agent trong LAN kết nối bằng IP LAN của máy chạy server, không dùng `0.0.0.0`; hãy dùng nhất quán cùng địa chỉ server để tránh chọn MAC/client_id khác khi đổi tuyến mạng. `METRICS_DB_INTERVAL_SEC` giới hạn tần suất cập nhật metrics trong MySQL theo từng Agent (mặc định 60 giây; `0` để tắt).

Chạy giao diện React

Trong terminal khác, từ thư mục `frontend`:

bash
npm install
npm run dev -- --host 0.0.0.0

Mở `http://localhost:5173` trên máy chạy ứng dụng, hoặc dùng `http://<IP-LAN-của-server>:5173` từ máy khác. Dev server chuyển tiếp `/api` và `/ws` tới API ở cổng 8000. Nếu API chạy ở máy/địa chỉ khác, đặt `VITE_API_BASE_URL` trước khi chạy Vite (ví dụ `http://<IP-server>:8000`); khi gọi trực tiếp API khác origin, cần cho phép origin của giao diện trong `CORS_ORIGINS`.

Ứng dụng desktop Windows
------------------------

Từ thư mục `frontend`, chạy `npm run desktop` để build và mở ứng dụng Electron. Để tạo bộ cài Windows NSIS, chạy `npm run desktop:windows`; đầu ra nằm trong `frontend/release`. Ở màn hình đăng nhập, đặt địa chỉ gốc API (ví dụ `https://192.168.1.10:8000`) trước khi đăng nhập. Thêm `http://127.0.0.1:4173` vào `CORS_ORIGINS` trên Server. Khi API dùng HTTPS khác origin, đặt `AUTH_COOKIE_SECURE=true`; cookie phiên khi HTTPS dùng SameSite=None và chỉ hoạt động qua TLS. Không dùng HTTP cho đăng nhập từ xa.

Quản lý tiến trình
------------------

Đặt `PROCESS_CONTROL_TOKEN` trong `.env` Server thành chuỗi ngẫu nhiên tối thiểu 32 ký tự. Chỉ tài khoản Admin được tải danh sách hoặc kết thúc tiến trình; cần nhập token này trong **Cài đặt → Quản lý tiến trình**. Lệnh kết thúc chỉ cho phép tiến trình cùng người dùng với Agent và yêu cầu xác nhận trong giao diện. Không dùng lại token này làm `AGENT_TOKEN`.

Đăng nhập và phân quyền
-----------------------

Sau khi cập nhật code, chạy `python -m backend.database.init_db` để tạo thêm các bảng tài khoản và phiên đăng nhập. Tạo tài khoản quản trị đầu tiên từ thư mục gốc dự án:

```powershell
python -m backend.auth.manage_users create --username netadmin --role admin
```

Nhập mật khẩu khi được hỏi; mật khẩu tối thiểu 12 ký tự và không xuất hiện trong lịch sử lệnh. Sau đó đăng nhập ở giao diện bằng tài khoản vừa tạo. Không có mật khẩu mặc định và không cần đăng nhập riêng trên từng Agent.

Quản trị viên có thể tạo tài khoản Viewer, Operator hoặc Admin tại **Cài đặt → Quản lý tài khoản**. Viewer chỉ xem dữ liệu; Operator được gửi các lệnh được backend cho phép; Admin quản lý tài khoản và có quyền Operator. Backend kiểm tra quyền cho từng API, vì vậy chỉ ẩn nút trên giao diện không được xem là cơ chế bảo vệ. Tài khoản ban đầu hoặc trường hợp cần khôi phục quyền có thể quản lý từ terminal:

```powershell
python -m backend.auth.manage_users list
python -m backend.auth.manage_users set-role --username ten_dang_nhap --role operator
python -m backend.auth.manage_users set-password --username ten_dang_nhap
```

Phiên đăng nhập hết hạn sau 8 giờ theo mặc định. Đặt `AUTH_SESSION_TTL_HOURS` trong khoảng 1–168 nếu cần thay đổi. Khi dùng HTTPS, đặt `AUTH_COOKIE_SECURE=true`; không đưa dịch vụ đăng nhập lên Internet qua HTTP. Khi mở giao diện qua IP LAN, thêm origin giao diện vào `CORS_ORIGINS` trong `.env` (ví dụ `http://192.168.1.10:5173`) rồi khởi động lại API; cấu hình này cũng được dùng để kiểm tra origin của WebSocket.

Remote access (màn hình chỉ đọc và file allowlist)
--------------------------------------------------

Tính năng này chỉ dành cho Admin và mặc định **tắt trên Agent**. Agent cần được chủ máy bật quyền và xác nhận trong hộp thoại lúc khởi động; khi có phiên, khay hệ thống hiển thị “ĐANG ĐƯỢC ADMIN GIÁM SÁT” và có mục dừng phiên. Chế độ hiện tại không điều khiển chuột/bàn phím. Admin có thể lên lịch tắt máy/khởi động lại cho đúng Agent đang chọn và Online từ trang Tổng quan hoặc trong phiên giám sát; sau khi Admin xác nhận, Agent Windows chờ 20 giây khi Restart và 60 giây khi Shutdown. Người tại máy có thể hủy bằng `shutdown /a`. Duyệt/tải file chỉ nằm trong thư mục allowlist; chỉ preview TXT/MD/CSV/JSON/LOG tối đa 8 KiB và tải tệp tối đa 5 MiB. Hệ thống ghi metadata phiên/thao tác vào `remote_sessions` và `remote_audit_events`, không ghi nội dung tệp hay khung hình.

Remote access truyền màn hình và file nên **không chạy qua TCP/HTTP không mã hóa**. Dùng certificate TLS hợp lệ cho IP/DNS của Server (SAN phải khớp địa chỉ Agent dùng), cấu hình Server `.env`:

```dotenv
AGENT_TOKEN=<chuoi-bi-mat-ngau-nhien-dung-chung>
TCP_TLS_CERTFILE=C:\LanMonitor\certs\server-cert.pem
TCP_TLS_KEYFILE=C:\LanMonitor\certs\server-key.pem
```

Phân phối CA/certificate tin cậy tới máy Agent bằng kênh an toàn. Trên từng máy Agent, sao chép `.env.agent.example` thành `.env`, sửa `SERVER_HOST`, `AGENT_TOKEN` giống Server và `SERVER_CA_FILE` trỏ tới CA. Để bật remote access, chủ máy đặt:

Agent trong cùng LAN hoặc hotspot kết nối đến IP LAN hiện tại của Server trên cổng TCP `9000` (không dùng `127.0.0.1` hay `0.0.0.0`). Lấy IPv4 hiện tại từ `ipconfig`; địa chỉ có thể đổi khi chuyển Wi-Fi/hotspot. Certificate TLS của Server phải có SAN chứa đúng IP mà Agent dùng. CA certificate được cài ở Agent phải là CA đã ký certificate Server. Chỉ mở TCP `9000` cho mạng nội bộ tin cậy qua firewall; không chuyển tiếp cổng này ra Internet. Nếu Agent chỉ cần gửi telemetry thì không cần mở cổng HTTP/API `8000` cho máy Agent.

Trên Windows Server, nếu Wi-Fi/hotspot là mạng riêng/tin cậy, mở PowerShell bằng quyền Administrator và chạy các lệnh sau. Rule giới hạn kết nối vào cổng TCP `9000` từ subnet nội bộ trên card Wi-Fi:

```powershell
$serverIp = Get-NetIPAddress -InterfaceAlias "Wi-Fi" -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    Select-Object -First 1 -ExpandProperty IPAddress
if (-not $serverIp) { throw "Không tìm thấy IPv4 trên Wi-Fi" }
Set-NetConnectionProfile -InterfaceAlias "Wi-Fi" -NetworkCategory Private
$ruleName = "LAN Monitor TCP Agent 9000 (LocalSubnet)"
if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort 9000 -LocalAddress $serverIp -RemoteAddress LocalSubnet -Profile Private -InterfaceAlias "Wi-Fi"
}
"Cho Agent kết nối tới Server tại $serverIp`:9000"
```

Không đổi profile hoặc mở cổng trên Wi-Fi công cộng/khách. Có thể kiểm tra cổng từ máy Agent bằng `Test-NetConnection <IP-Server> -Port 9000`; cần thấy `TcpTestSucceeded: True`. Khi dùng mạng nhà, DHCP reservation giúp IP Server ổn định. Hotspot thường không hỗ trợ reservation; nếu IP đổi, cập nhật `SERVER_HOST` trên Agent và cấp certificate mới có SAN khớp IP đó, sau đó khởi động lại Server.

Để thêm Agent vào cùng mạng:

1. Kết nối cả Server và máy Agent vào cùng Wi-Fi/hotspot; trên Server lấy IPv4 Wi-Fi bằng `ipconfig`.
2. Trên máy Agent, sao chép `.env.agent.example` thành `.env` riêng. Đặt `SERVER_HOST` bằng IP Server, `AGENT_TOKEN` bằng token chung đã phân phối an toàn, và `SERVER_CA_FILE` trỏ đến CA certificate đã chép sang máy Agent. Không sao chép `.env` của Server, private key (`server.key`/`ca.key`) hoặc gửi token qua chat.
3. Nếu bật `AGENT_REMOTE_ACCESS_ENABLED=true`, đặt thư mục được chủ máy cho phép trong `AGENT_FILE_ROOTS`; chủ máy Agent cần chấp thuận hộp thoại lúc khởi động.
4. Cài Python và dependencies từ thư mục gốc mã nguồn bằng `pip install -r requirements.txt`. Chạy `Test-NetConnection <IP-Server> -Port 9000`, rồi chạy `python -m backend.agent.main`. Agent tự kết nối tới TCP Server và hiện Online trên giao diện khi kết nối thành công.

```dotenv
AGENT_REMOTE_ACCESS_ENABLED=true
AGENT_FILE_ROOTS=C:\Users\<ten-nguoi-dung>\Documents;C:\Users\<ten-nguoi-dung>\Desktop
```

Chỉ khai báo thư mục mà chủ máy chấp thuận. Sau đó khởi động lại Agent; hộp thoại xác nhận xuất hiện một lần mỗi lần chạy Agent, không phải từng phiên. Nếu TCP bị ngắt, phiên remote trên Agent cũng được dừng và cần mở phiên mới sau khi Agent kết nối lại. Ví dụ này cần chạy API bằng HTTPS, đặt `AUTH_COOKIE_SECURE=true` và cấu hình TLS HTTPS cho frontend/API (ví dụ reverse proxy có certificate). Dev `localhost` được phép dùng HTTP để thử cục bộ; không mở remote access qua địa chỉ LAN dùng HTTP.

Khởi tạo schema sau cập nhật:

```powershell
python -m backend.database.init_db
```

Đăng nhập giao diện bằng Admin, vào **Giám sát màn hình** và chọn **Mở phiên chỉ đọc**. Phiên tối đa 15 phút; Admin có thể đóng sớm. Nhật ký gần đây xem qua API `GET /api/remote/audit`. Mọi Agent kết nối vào listener TLS của Server cần được cấu hình `SERVER_CA_FILE` sau khi bật TLS.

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

Lệnh thông thường tới Agent đang Online dùng runtime.commands.send_command(...). `SHUTDOWN` và `RESTART` chỉ được gửi qua API remote-access dành cho Admin, nhắm vào một Agent cụ thể; có thể gửi từ trang Tổng quan khi Agent Online hoặc từ phiên remote access. Restart được lên lịch sau 20 giây, Shutdown sau 60 giây; người tại máy có thể hủy bằng `shutdown /a`. Không hỗ trợ lệnh shell tùy ý.

Agent thu thập dữ liệu (TV1)

Chạy thử riêng phần thu thập và đóng gói gói tin, không cần Server:

bash
python -m backend.agent.system_info --count 3 --interval 2 --server-host <IP máy chạy Server>

--server-host giúp Agent chọn đúng card mạng trong LAN. Các file chính:

File	Nội dung
backend/agent/system_info.py	Thu thập CPU, RAM, ổ đĩa, IP/MAC, hệ điều hành, uptime; collector.monitor_packet() trả về bytes để sock.sendall
backend/models/message.py	Tạo, kiểm tra, mã hóa, giải mã thông điệp phía Agent
backend/models/client_model.py, metrics_model.py, command_model.py	Các lớp Model
protocol/messages.md	Hợp đồng thông điệp Agent ↔ Server
Kiểm tra phần Server Core
bash
python -m unittest backend.tests.unit.test_message_parser backend.tests.integration.test_tcp_connection
Kiểm tra phần Agent (TV1)
bash
python -m unittest backend.tests.unit.test_heartbeat backend.tests.unit.test_tcp_client backend.tests.unit.test_command_handler backend.tests.integration.test_agent_packets_tcp
Chạy toàn bộ test
bash
python -m unittest discover -v

Sau khi cập nhật code, chạy `python -m backend.database.init_db` để áp dụng schema và chuyển bảng metrics hiện có sang chế độ chỉ giữ mẫu mới nhất. Lệnh này xóa các mẫu metrics cũ, nhưng không xóa clients hay commands; không dùng `--reset` trừ khi muốn xóa toàn bộ dữ liệu.

Metrics trong `client_metrics` chỉ giữ mẫu mới nhất cho mỗi máy. Log ứng dụng được ghi vào `logs/server.log`, `logs/agent.log` hoặc `logs/database.log` tùy chương trình chạy; mỗi file tự xoay vòng ở 5 MB và giữ tối đa 3 file cũ.

Trong MySQL Workbench, xem dữ liệu đã đổi sang dạng dễ đọc qua các VIEW `v_client_metrics_readable`, `v_clients_readable`, `v_commands_readable`. Bảng gốc vẫn giữ số byte và thời gian UTC để API/tính toán dùng chính xác; VIEW đổi RAM sang GiB, Disk sang TiB, uptime sang ngày/giờ/phút/giây và thời gian sang UTC+7.
