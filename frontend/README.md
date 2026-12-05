# LAN Monitor Client

Frontend React/Vite chạy độc lập với backend. Client chỉ cần biết địa chỉ REST API và WebSocket của server; không cần cài Python hoặc MySQL.

## Chạy giao diện

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

Mở URL Vite hiển thị trong terminal, mặc định `http://localhost:5173`.

## Kết nối server

Đặt các biến trong `frontend/.env.local` trước khi chạy hoặc build:

```env
VITE_API_BASE_URL=http://localhost:8000
# Không bắt buộc nếu WebSocket nằm cùng host với API tại đường dẫn /ws
VITE_WS_URL=ws://localhost:8000/ws
```

Khi frontend và server ở hai máy khác nhau, thay `localhost` bằng IP hoặc hostname truy cập được của máy server. `VITE_WS_URL` mặc định được suy ra từ `VITE_API_BASE_URL`, đổi `http` thành `ws` và dùng đường dẫn `/ws`. Sau khi đổi biến môi trường, khởi động lại Vite hoặc build lại client.

Server cần cho phép origin của client trong `CORS_ORIGINS`, ví dụ:

```env
CORS_ORIGINS=http://localhost:5173,http://192.168.1.20:5173
```

## Hợp đồng tích hợp

Client sử dụng các endpoint hiện có của backend:

- `GET /api/clients`
- `GET /api/clients/{client_id}/metrics?limit=...`
- `GET /api/commands?client_id=...`
- `POST /api/clients/{client_id}/commands` với JSON `{ "command_type": "PING_TEST", "parameter": {} }`
- WebSocket `/ws`

Chi tiết schema và sự kiện nằm trong [`../docs/api_contract.md`](../docs/api_contract.md). Nếu server đổi host, chỉ cần cập nhật cấu hình `VITE_*`; không cần sửa component giao diện.

## Build độc lập

```bash
npm run build
npm run preview
```

Thư mục `dist/` là bundle tĩnh để triển khai trên static hosting hoặc phục vụ bởi web server riêng. Cần cung cấp URL API/WebSocket phù hợp tại thời điểm build.