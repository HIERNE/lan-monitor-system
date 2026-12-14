"""FastAPI + TCP Server trong cùng một process (TV4).

    uvicorn backend.api.main:app --host 0.0.0.0 --port 8000

Mở http://localhost:8000/docs để thử API. Không chạy song song với
`python -m backend.server.main` vì hai bên cùng chiếm cổng TCP 9000.
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

import mysql.connector
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.logging_setup import setup_logging, shutdown_logging
from backend.api.routes import auth, clients, commands, metrics
from backend.api.routes import remote_access as remote_access_routes
from backend.api.websocket import WebSocketManager
from backend.auth import repository as auth_repository
from backend.auth.dependencies import SESSION_COOKIE_NAME
from backend.auth.security import token_digest
from backend.database import db_connection
from backend.repositories.client_repository import ClientRepository
from backend.server.main import PROJECT_ROOT, build_runtime, load_env_file
from backend.server.remote_screen_udp import RemoteScreenUdpServer
from backend.services.monitoring_service import DbEventHandler
from backend.services.remote_access import RemoteAccessManager

load_env_file(PROJECT_ROOT / ".env")

log = logging.getLogger(__name__)
ws_manager = WebSocketManager()
remote_access_manager = RemoteAccessManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_env_file(PROJECT_ROOT / ".env")
    log_path = setup_logging(PROJECT_ROOT)
    if log_path:
        log.info("ghi log đầy đủ vào %s", log_path)
    ws_manager.bind_loop(asyncio.get_running_loop())
    try:
        count = ClientRepository().mark_all_offline()  # socket cũ đã mất khi khởi động lại
        log.info("đặt %s máy về Offline khi khởi động", count)
    except mysql.connector.Error as exc:
        log.error("MySQL chưa sẵn sàng khi khởi động: %s", exc)

    runtime = build_runtime(
        handler=DbEventHandler(
            notifier=ws_manager.notify_threadsafe,
            remote_access=remote_access_manager,
        )
    )
    udp_host = os.environ.get("REMOTE_SCREEN_UDP_HOST", "0.0.0.0").strip() or "0.0.0.0"
    udp_port = int(os.environ.get("REMOTE_SCREEN_UDP_PORT", "9002"))
    udp_server = RemoteScreenUdpServer(
        remote_access_manager.handle_udp_frame,
        host=udp_host,
        port=udp_port,
    )
    udp_server.start_background()
    remote_access_manager.udp_server = udp_server
    remote_access_manager.udp_port = udp_server.port
    remote_access_manager.bind(runtime.connections, ws_manager.notify_user_threadsafe)
    remote_access_manager.start_expiry_worker()
    runtime.server.start_background()
    app.state.runtime = runtime
    app.state.remote_access = remote_access_manager
    app.state.remote_screen_udp_server = udp_server
    log.info("TCP Server lắng nghe cổng %s", runtime.server.bound_port)
    log.info("Remote screen UDP lắng nghe cổng %s", udp_server.port)
    try:
        yield
    finally:
        remote_access_manager.stop()
        runtime.server.stop()
        udp_server.stop()
        shutdown_logging()


app = FastAPI(title="LAN Monitor API", version="1.0.0", lifespan=lifespan)

load_env_file(PROJECT_ROOT / ".env")
origins = os.environ.get(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:4173",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)
app.include_router(auth.router)
app.include_router(clients.router)
app.include_router(metrics.router)
app.include_router(commands.router)
app.include_router(remote_access_routes.router)


@app.exception_handler(mysql.connector.Error)
async def database_error_handler(request: Request, exc: mysql.connector.Error):
    log.error("lỗi MySQL ở %s: %s", request.url.path, exc)
    return JSONResponse(status_code=503, content={"detail": "Cơ sở dữ liệu không khả dụng"})


@app.get("/api/health", tags=["health"])
def health(request: Request):
    db_ok = db_connection.ping()
    body = {
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
        "tcp_port": request.app.state.runtime.server.bound_port,
        "websocket_clients": ws_manager.count,
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=body)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    origin = ws.headers.get("origin")
    allowed_origins = {o.strip() for o in origins.split(",") if o.strip()}
    if origin and origin not in allowed_origins:
        await ws.close(code=1008)
        return
    token = ws.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        await ws.close(code=1008)
        return
    session_hash = token_digest(token)
    session = auth_repository.get_active_session(session_hash)
    if session is None:
        await ws.close(code=1008)
        return

    await ws_manager.connect(ws, int(session["user_id"]))
    try:
        while True:
            try:
                await asyncio.wait_for(ws.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                if auth_repository.get_active_session(session_hash) is None:
                    await ws.close(code=1008)
                    return
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(ws)
