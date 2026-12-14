# Hợp đồng API (TV4 → TV5)

Chạy: `uvicorn backend.api.main:app --host 0.0.0.0 --port 8000` (đã gồm TCP Server cổng 9000).
Thử nhanh: http://localhost:8000/docs

Quy ước: JSON UTF-8. Thời gian là chuỗi ISO-8601 UTC kết thúc bằng `Z`
(ví dụ `2026-11-29T15:44:33.658Z`). Dung lượng tính bằng **byte**, phần trăm 0–100.
`client_id` có thể chứa dấu `:` (địa chỉ MAC): khi đưa vào URL hãy dùng `encodeURIComponent`.
Lỗi trả dạng `{"detail": "..."}`. MySQL không khả dụng → HTTP 503.

## REST

| Method | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/api/health` | `{status, database, tcp_port, websocket_clients}`; 503 nếu MySQL lỗi |
| GET | `/api/summary` | `{total, online, offline}` |
| GET | `/api/clients?status=Online\|Offline` | Danh sách máy (bỏ `status` để lấy tất cả) |
| GET | `/api/clients/{client_id}` | Chi tiết một máy; 404 nếu không có |
| GET | `/api/clients/{client_id}/metrics?limit=100` | Mẫu metrics hiện tại (mảng tối đa 1 phần tử); `limit` 1–500 được giữ để tương thích |
| POST | `/api/clients/{client_id}/commands` | Gửi lệnh; body `{"command_type":"PING_TEST","parameter":{}}` |
| GET | `/api/commands?client_id=&limit=100` | Lịch sử lệnh, mới nhất trước |
| GET | `/api/commands/{command_id}` | Một lệnh |

### Client
`client_id, hostname, ip_address, mac_address, network_name, os_name, cpu_name, cpu_cores,
cpu_threads, ram_total, disk_total, boot_time, status ("Online"|"Offline"), first_seen,
last_seen, updated_at`

### Metric
`metric_id, client_id, cpu_usage, ram_used, ram_free, ram_usage, disk_used, disk_free,
disk_usage, uptime_seconds, collected_at, received_at`

`client_metrics` chỉ lưu một mẫu mới nhất cho mỗi `client_id`; mỗi gói `monitor` cập nhật mẫu đó, không tạo lịch sử. `limit` còn trên API để tương thích client cũ nhưng kết quả tối đa một phần tử.

### Command
`command_id, client_id, command_type, parameter, status, result_message, exit_code,
created_at, completed_at`

Vòng đời `status`: `PENDING` (đã gửi, chờ Agent) → `SUCCESS` | `FAILED`.
Mã trả về của POST: **202** đã gửi (status `PENDING`); **404** máy không tồn tại;
**409** máy đang Offline (lệnh vẫn được ghi vào lịch sử với status `FAILED`);
**422** `command_type`/parameter không hợp lệ.
Muốn biết kết quả: nghe WebSocket `command_result` hoặc gọi lại `GET /api/commands/{id}`.

Allowlist gồm `PING_TEST`, `LIST_PROCESSES`, `TERMINATE_PROCESS`, `TERMINATE_PROCESS_GROUP`. Các lệnh quản lý tiến trình yêu cầu phiên đăng nhập Admin và CSRF hợp lệ. `PROCESS_CONTROL_TOKEN` phải được cấu hình trên Server với tối thiểu 32 ký tự để bật tính năng; token không gửi từ giao diện hay qua TCP. Token chưa cấu hình → **503**.

- `LIST_PROCESSES`: parameter `{}`; Agent chỉ trả ứng dụng giao diện đang hoạt động của cùng user, tối đa 200 PID. Windows dùng cửa sổ Taskbar; macOS dùng Cocoa/NSWorkspace, không cần quyền Automation.
- `TERMINATE_PROCESS`: parameter `{"pid":1234,"process_name":"notepad.exe"}`. Agent đối chiếu cả PID và tên để chặn PID tái sử dụng, kiểm tra cửa sổ vẫn đang mở, từ chối tiến trình hệ thống/Agent và tiến trình của user khác. Kết quả được lưu trong `result_message`.
- `TERMINATE_PROCESS_GROUP`: parameter `{"pids":[1234,1235],"process_name":"Zalo.exe"}`; kết thúc các PID cùng tên đã chọn sau khi Agent xác minh tất cả thuộc cùng user và vẫn là ứng dụng giao diện. Giới hạn tối đa 64 PID mỗi lệnh.

Các lệnh taskkill không thực thi shell, nhưng vẫn có thể làm mất dữ liệu chưa lưu. Backend API cần đặt trong LAN tin cậy; dùng HTTPS/TLS nếu đi qua mạng không tin cậy.

## WebSocket `ws://<host>:8000/ws`

Server chỉ đẩy tin, React không cần gửi gì. Mỗi tin: `{"type": "...", "data": {...}}`

| type | data |
|---|---|
| `client_online` | `client_id, hostname` |
| `client_offline` | `client_id, reason` (`timeout` hoặc `disconnect`) |
| `metric_updated` | `client_id, cpu_usage, ram_usage, disk_usage, collected_at, last_seen` |
| `command_result` | `client_id, command_id, status` |

Khi nhận tin, React có thể cập nhật thẻ máy ngay, hoặc gọi lại REST để lấy dữ liệu đầy đủ.
Nên tự kết nối lại sau vài giây nếu WebSocket bị đóng.
