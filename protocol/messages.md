Giao thức Agent ↔ Server (protocol/messages.md)

Người soạn: TV1 (Hậu). Mã nguồn tham chiếu phía Agent: backend/models/message.py. Đã đối chiếu với phần "Hợp đồng với các thành viên khác" trong README.md (Server Core, TV3). Mọi thay đổi giao thức phải báo cả nhóm và cập nhật file này TRƯỚC khi sửa code.

1. Quy tắc chung
Mục	Quy ước
Kênh truyền	TCP Socket, Agent là bên chủ động kết nối tới Server
Địa chỉ Server	IP của máy chạy Server (không dùng 0.0.0.0), cổng mặc định 9000, cấu hình trong .env
Định dạng	Mỗi thông điệp là một đối tượng JSON: {"type": "...", "data": {...}}
Mã hóa	UTF-8
Phân cách	Mỗi thông điệp một dòng, kết thúc bằng ký tự xuống dòng \n. Không có \n thô bên trong JSON (xuống dòng trong chuỗi luôn được escape)
Kích thước tối đa	64 KB mỗi thông điệp
Thời gian	ISO-8601, UTC, mili giây, ví dụ 2026-11-18T02:00:00.000+00:00
Dung lượng	Byte (số nguyên không âm)
Phần trăm	Số thực 0 đến 100, làm tròn 1 chữ số
Giá trị trạng thái	Viết HOA: SUCCESS, FAILED
Trường thừa	Bên nhận bỏ qua trường không biết (để mở rộng mà không vỡ bản cũ)
Giá trị null	Chỉ các trường ghi "null được" trong bảng bên dưới
received_at	Do Server tự gán (giờ UTC lúc nhận) để ghi last_seen; Agent không gửi trường này

Xác thực: khi Server cấu hình `AGENT_TOKEN`, mọi gói Agent gửi lên phải có
`data.token` trùng token cấu hình. Agent gắn token vào `monitor`, `heartbeat`
và `command_result`; Server kiểm tra rồi loại trường này trước khi chuyển sự kiện
cho phần lưu trữ/API. Không cấu hình token thì trường này không bắt buộc.

TCP là dòng byte: một lần recv có thể chứa nửa thông điệp hoặc nhiều thông điệp, nên phía nhận phải đệm rồi tách theo \n (Server Core đã làm bằng FrameBuffer).

2. Các loại thông điệp
type	Hướng	Khi nào gửi
monitor	Agent → Server	Định kỳ (mặc định 5 giây)
heartbeat	Agent → Server	Định kỳ (mặc định 5 giây) để chứng tỏ còn sống
command	Server → Agent	Khi Admin gửi lệnh (Server gọi runtime.commands.send_command(...))
command_result	Agent → Server	Sau khi Agent xử lý xong một command
remote_access	Agent → Server	Kết quả remote access hoặc khung hình trong phiên được cho phép

Quy ước "bắt buộc" và "Agent gửi thêm": mỗi bảng dưới đây ghi rõ trường nào là bộ tối thiểu theo hợp đồng của Server (cột Bắt buộc: có) và trường nào Agent gửi thêm cho đủ dữ liệu giám sát (cột Bắt buộc: không, hoặc null được).

2.1. monitor: thông tin định danh, cấu hình và tài nguyên

Tối thiểu theo hợp đồng: client_id, hostname. Agent luôn gửi đủ toàn bộ các trường dưới đây.

Trường	Kiểu	Bắt buộc	Null được	Ý nghĩa
client_id	chuỗi khác rỗng	có	không	Định danh máy. Ví dụ trong README là agent-pc-001; bản Agent hiện lấy MAC của card mạng đang dùng
hostname	chuỗi	có	không	Tên máy
ip_address	chuỗi	không	không	IP trong LAN
mac_address	chuỗi	không	không	AA:BB:CC:DD:EE:FF
network_name	chuỗi	không	có	Tên card mạng (Wi-Fi, Ethernet, eth0...)
os_name	chuỗi	không	không	Ví dụ Windows 11 (10.0.22631)
cpu_name	chuỗi	không	có	Tên CPU, null nếu hệ điều hành không cung cấp
cpu_cores	số nguyên ≥ 0	không	có	Số lõi vật lý
cpu_threads	số nguyên ≥ 0	không	có	Số luồng logic
cpu_usage	%	không	không	CPU đang dùng
ram_total / ram_used / ram_free	số nguyên ≥ 0 (byte)	không	không	ram_free là bộ nhớ khả dụng; ram_used = ram_total - ram_free
ram_usage	%	không	không	ram_used / ram_total
disk_total / disk_used / disk_free	số nguyên ≥ 0 (byte)	không	không	Ổ hệ thống (ổ C: trên Windows, / trên Linux/macOS)
disk_usage	%	không	không	disk_used / disk_total
boot_time	ISO-8601	không	không	Thời điểm máy khởi động
uptime_seconds	số nguyên ≥ 0	không	không	Số giây từ lúc khởi động
collected_at	ISO-8601	không	không	Thời điểm thu thập mẫu metrics hiện tại

Ràng buộc thêm: ram_used ≤ ram_total, disk_used ≤ disk_total.

json
{
  "type": "monitor",
  "data": {
    "client_id": "AA:BB:CC:DD:EE:FF",
    "hostname": "PC-LAB-01",
    "ip_address": "192.168.1.21",
    "mac_address": "AA:BB:CC:DD:EE:FF",
    "network_name": "Ethernet",
    "os_name": "Windows 11 (10.0.22631)",
    "cpu_name": "Intel(R) Core(TM) i5",
    "cpu_cores": 6,
    "cpu_threads": 12,
    "cpu_usage": 12.5,
    "ram_total": 16000000000,
    "ram_used": 8000000000,
    "ram_free": 8000000000,
    "ram_usage": 50.0,
    "disk_total": 500000000000,
    "disk_used": 200000000000,
    "disk_free": 300000000000,
    "disk_usage": 40.0,
    "boot_time": "2026-11-18T01:00:00.000+00:00",
    "uptime_seconds": 3600,
    "collected_at": "2026-11-18T02:00:00.000+00:00"
  }
}
2.2. heartbeat

Tối thiểu theo hợp đồng: client_id. Agent gửi kèm sent_at.

Trường	Kiểu	Bắt buộc	Ý nghĩa
client_id	chuỗi khác rỗng	có	Máy gửi
sent_at	ISO-8601	không	Thời điểm gửi
json
{
  "type": "heartbeat",
  "data": {
    "client_id": "AA:BB:CC:DD:EE:FF",
    "sent_at": "2026-11-18T02:00:05.000+00:00"
  }
}
2.3. command (Server → Agent)

Server gửi bằng send_command(client_id=..., command_id=..., command_type="PING_TEST", parameter={}). Khóa tham số là parameter (không phải params).

| Trường | Kiểu | Bắt buộc | Ý nghĩa |
|---|---|---|---|
| `command_id` | Chuỗi khác rỗng | Có | Mã lệnh duy nhất, dùng để ghép với kết quả (ví dụ `cmd-1`) |
| `command_type` | Một trong `PING_TEST`, `SHUTDOWN`, `RESTART`, `SCREEN`, `GET_CONFIG`, `LIST_PROCESSES`, `TERMINATE_PROCESS`, `TERMINATE_PROCESS_GROUP`, `REMOTE_ACCESS` | Có | Loại lệnh |
| `client_id` | Chuỗi khác rỗng | Không | Máy đích |
| `parameter` | Đối tượng JSON (có thể rỗng `{}`) | Không | Tham số riêng của lệnh |
| `sent_at` | ISO-8601 | Không | Thời điểm Server gửi |

Bản hiện tại cho phép PING_TEST và ba lệnh quản lý tiến trình. Chúng yêu cầu
phiên đăng nhập Admin, CSRF token hợp lệ và PROCESS_CONTROL_TOKEN được cấu hình
trên Server (tối thiểu 32 ký tự) để bật tính năng:

- LIST_PROCESSES nhận parameter `{}` và trả danh sách ứng dụng giao diện đang hoạt động dạng JSON trong `command_result.result_message`.
- TERMINATE_PROCESS nhận `{"pid":1234,"process_name":"notepad.exe"}` để kết thúc một PID cụ thể.
- TERMINATE_PROCESS_GROUP nhận `{"pids":[1234,1235],"process_name":"Zalo.exe"}` để kết thúc các PID cùng tên sau khi Agent kiểm tra lại quyền sở hữu, tên và trạng thái hiển thị. Giới hạn 64 PID; UI phải xác nhận số lượng và tên ứng dụng trước khi gửi.

SHUTDOWN/RESTART chỉ được gửi qua API remote-access dành cho Admin; Windows dùng
đếm ngược 20 giây, macOS dùng System Events và có thể yêu cầu quyền Automation
tại máy. SCREEN và GET_CONFIG không nằm trong allowlist REST command hiện tại.
REMOTE_ACCESS dùng giao thức phiên riêng, không nhận qua endpoint command
thông thường.

json
{
  "type": "command",
  "data": {
    "command_id": "cmd-1",
    "client_id": "AA:BB:CC:DD:EE:FF",
    "command_type": "PING_TEST",
    "parameter": {},
    "sent_at": "2026-11-18T02:01:00.000+00:00"
  }
}
2.4. command_result (Agent → Server)

Tối thiểu theo hợp đồng: client_id, command_id, status. Agent gửi đủ các trường dưới đây.

Trường	Kiểu	Bắt buộc	Null được	Ý nghĩa
client_id	chuỗi khác rỗng	có	không	Máy trả lời
command_id	chuỗi khác rỗng	có	không	Mã lệnh đang trả lời
status	SUCCESS hoặc FAILED	có	không	Kết quả (viết hoa)
result_message	chuỗi (có thể rỗng)	không	không	Nội dung kết quả hoặc thông báo lỗi
exit_code	số nguyên	không	có	Mã thoát nếu có
finished_at	ISO-8601	không	không	Thời điểm xử lý xong
json
{
  "type": "command_result",
  "data": {
    "command_id": "cmd-1",
    "client_id": "AA:BB:CC:DD:EE:FF",
    "status": "SUCCESS",
    "result_message": "pong",
    "exit_code": 0,
    "finished_at": "2026-11-18T02:01:00.250+00:00"
  }
}
2.5. remote_access (Agent → Server)

Chỉ dùng trong phiên Admin đã mở khi Agent được chủ máy cho phép. Thông điệp
cần `client_id`, `session_id`, `kind` và `token` nếu Server bật AGENT_TOKEN.
Các `kind` TCP hợp lệ: `response`, `screen_error`,
`download_begin`, `download_chunk`, `download_end`, `session_closed`.
Ảnh màn hình truyền riêng qua UDP cổng 9002 (có thể cấu hình bằng
`REMOTE_SCREEN_UDP_PORT`), không nằm trong JSON/TCP. Server cấp khóa ngẫu nhiên
riêng cho mỗi phiên qua TLS TCP; mỗi datagram dùng AES-GCM, có session ID, số
thứ tự frame/mảnh và kích thước đích. Datagrams tối đa 1200 byte; JPEG tối đa
1.500.000 byte, frame không đầy đủ hoặc quá hạn sẽ bị bỏ. Agent nhắm mục tiêu
2560x1440 và giảm chất lượng/kích thước nếu cần. Điều khiển phiên và dữ liệu
file vẫn đi qua TCP/TLS; không ghi payload vào log hoặc audit DB. Chỉ mở
UDP 9002 trên mạng nội bộ tin cậy.

3. Cách dùng trong code
python
from backend.models import message

# Agent: tạo và gửi (đã kèm "\n")
sock.sendall(message.encode_message(message.build_heartbeat(client_id)))
# hoặc dùng sẵn: sock.sendall(collector.monitor_packet())

# Agent: đọc lệnh Server gửi xuống (đã tách từng dòng)
try:
    msg = message.decode_message(line)
except message.ProtocolError as exc:
    log.warning("Bỏ qua thông điệp sai: %s", exc)      # KHÔNG để sập Agent

message.py phục vụ Agent (tạo gói tin, đọc lệnh) và các test. Server Core có bộ tách/kiểm tra riêng (FrameBuffer, parser trong backend/server).

4. Gợi ý ánh xạ sang CSDL (Hiển quyết định cuối cùng)
Bảng	Lấy từ monitor
clients (thông tin hiện tại, insert/update theo client_id)	client_id, hostname, ip_address, mac_address, os_name, cpu_name, cpu_cores, cpu_threads, ram_total, disk_total, boot_time
client_metrics (một mẫu mới nhất cho mỗi client_id; upsert theo client_id)	client_id, collected_at (hoặc received_at của Server), cpu_usage, ram_used, ram_free, ram_usage, disk_used, disk_free, disk_usage, uptime_seconds
commands	các trường của command và command_result
5. Các điểm giao thức đã được đối chiếu với parser và code hiện tại

1. Token nằm trong `data.token`, lấy từ `AGENT_TOKEN`; khi bật, Agent gửi token
   cùng mọi gói lên Server và Server loại token sau khi xác thực.
2. Các trường phần trăm là `cpu_usage`, `ram_usage`, `disk_usage`, miền 0–100.
3. Server chấp nhận và bỏ qua trường không biết.
4. Server gửi `command_id`, `client_id`, `command_type`, `parameter` và `sent_at`.
5. `client_id` hiện dùng MAC của card mạng được chọn; đây là định danh thử nghiệm.
6. Kết quả lệnh dùng `SUCCESS` hoặc `FAILED`.

6. Hạn chế đã biết
client_id theo MAC chỉ là định danh thử nghiệm (MAC có thể đổi hoặc bị giả mạo). Có thể nâng cấp sang UUID lưu bền vững mà không đổi giao thức.
Agent TCP hỗ trợ TLS tùy chọn; remote access chỉ nên bật khi Agent TCP và Admin TCP dùng TLS. Admin TCP luôn yêu cầu TLS.
