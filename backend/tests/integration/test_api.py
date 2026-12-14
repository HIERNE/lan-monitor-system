"""Kiểm thử REST API + WebSocket (TV4): TC-09, TC-11 và luồng lệnh qua Agent giả.

Chạy uvicorn thật trong một thread (cổng ngẫu nhiên, TCP Server cổng ngẫu nhiên)
nên không đụng vào Server đang chạy của bạn. Cần MySQL; không có thì tự bỏ qua.
"""

import json
import http.cookiejar
import os
import socket
import threading
import time
import unittest
import uuid
import urllib.error
import urllib.parse
import urllib.request

from backend.database import db_connection as db
from backend.database.init_db import init_db
from backend.auth import repository as auth_repository
from backend.auth.security import hash_password
from backend.tests.sample_data import sample_monitor_data

CLIENT_ID = "TEST:AA:BB:CC:00:00:01"


class ApiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import uvicorn
            if not db.ping():
                raise RuntimeError("ping thất bại")
            init_db()
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"Không chạy được test API: {exc}")

        cls._old_tcp_port = os.environ.get("TCP_PORT")
        cls._old_agent_token = os.environ.get("AGENT_TOKEN")
        cls._old_process_control_token = os.environ.get("PROCESS_CONTROL_TOKEN")
        cls._old_tcp_tls_certfile = os.environ.get("TCP_TLS_CERTFILE")
        cls._old_tcp_tls_keyfile = os.environ.get("TCP_TLS_KEYFILE")
        os.environ["TCP_PORT"] = "0"
        os.environ["AGENT_TOKEN"] = ""
        os.environ["PROCESS_CONTROL_TOKEN"] = "0123456789abcdef0123456789abcdef"
        os.environ["TCP_TLS_CERTFILE"] = ""
        os.environ["TCP_TLS_KEYFILE"] = ""
        from backend.api.main import app

        cls.app = app
        config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
        cls.server = uvicorn.Server(config)
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.time() + 10
        while not cls.server.started and time.time() < deadline:
            time.sleep(0.05)
        if not cls.server.started:
            raise unittest.SkipTest("uvicorn không khởi động được")
        port = cls.server.servers[0].sockets[0].getsockname()[1]
        cls.base = f"http://127.0.0.1:{port}"
        cls.ws_url = f"ws://127.0.0.1:{port}/ws"
        cls.tcp_port = app.state.runtime.server.bound_port
        cls.auth_username = f"api_test_{uuid.uuid4().hex[:12]}"
        cls.auth_password = "integration-test-password"
        cls.auth_user_id = auth_repository.create_user(
            cls.auth_username,
            hash_password(cls.auth_password),
            "admin",
        )

    @classmethod
    def tearDownClass(cls):
        server = getattr(cls, "server", None)
        if server is not None:
            server.should_exit = True
            cls.thread.join(timeout=10)
        if getattr(cls, "auth_user_id", None) is not None:
            with db.transaction() as cur:
                cur.execute("DELETE FROM auth_users WHERE user_id = %s", (cls.auth_user_id,))
        if getattr(cls, "_old_tcp_port", None) is None:
            os.environ.pop("TCP_PORT", None)
        else:
            os.environ["TCP_PORT"] = cls._old_tcp_port
        if getattr(cls, "_old_agent_token", None) is None:
            os.environ.pop("AGENT_TOKEN", None)
        else:
            os.environ["AGENT_TOKEN"] = cls._old_agent_token
        if getattr(cls, "_old_process_control_token", None) is None:
            os.environ.pop("PROCESS_CONTROL_TOKEN", None)
        else:
            os.environ["PROCESS_CONTROL_TOKEN"] = cls._old_process_control_token
        if getattr(cls, "_old_tcp_tls_certfile", None) is None:
            os.environ.pop("TCP_TLS_CERTFILE", None)
        else:
            os.environ["TCP_TLS_CERTFILE"] = cls._old_tcp_tls_certfile
        if getattr(cls, "_old_tcp_tls_keyfile", None) is None:
            os.environ.pop("TCP_TLS_KEYFILE", None)
        else:
            os.environ["TCP_TLS_KEYFILE"] = cls._old_tcp_tls_keyfile

    def setUp(self):
        self._cleanup()
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookie_jar)
        )
        self.csrf_token = None
        status, result = self.http(
            "POST",
            "/api/auth/login",
            {"username": self.auth_username, "password": self.auth_password},
        )
        self.assertEqual(status, 200)
        self.csrf_token = result["csrf_token"]

    def tearDown(self):
        self.http("POST", "/api/auth/logout")
        self._cleanup()

    def _cleanup(self):
        with db.transaction() as cur:
            cur.execute("DELETE FROM clients WHERE client_id LIKE 'TEST:%'")
        self.app.state.runtime.clients._handler._last_metrics_db_write.pop(CLIENT_ID, None)

    # ---- tiện ích ----
    def http(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        if method in {"POST", "PATCH"} and self.csrf_token and path != "/api/auth/login":
            request_headers.setdefault("X-CSRF-Token", self.csrf_token)
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers=request_headers)
        try:
            with self.opener.open(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read() or b"null")

    def http_anonymous(self, method, path):
        req = urllib.request.Request(self.base + path, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read() or b"null")

    def connect_agent(self, **override):
        sock = socket.create_connection(("127.0.0.1", self.tcp_port))
        data = sample_monitor_data()
        data.update(client_id=CLIENT_ID, mac_address=CLIENT_ID[5:])
        data.update(override)
        sock.sendall((json.dumps({"type": "monitor", "data": data}) + "\n").encode())
        self.wait_for(lambda: self.http("GET", "/api/clients/" + urllib.parse.quote(CLIENT_ID))[0] == 200)
        return sock

    def wait_for(self, condition, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return
            time.sleep(0.1)
        self.fail("điều kiện không đạt trong thời gian chờ")


class TestRest(ApiTestCase):
    def test_clients_require_login(self):
        self.assertEqual(self.http_anonymous("GET", "/api/clients")[0], 401)

    def test_admin_can_create_and_change_user_role(self):
        username = f"created_{uuid.uuid4().hex[:12]}"
        status, created = self.http(
            "POST",
            "/api/auth/users",
            {"username": username, "password": "created-test-password", "role": "viewer"},
        )
        self.assertEqual((status, created["role"]), (201, "viewer"))
        try:
            status, updated = self.http(
                "PATCH",
                f"/api/auth/users/{username}",
                {"role": "operator"},
            )
            self.assertEqual((status, updated["role"]), (200, "operator"))
        finally:
            with db.transaction() as cur:
                cur.execute("DELETE FROM auth_users WHERE username = %s", (username,))

    def test_viewer_cannot_send_commands(self):
        username = f"viewer_{uuid.uuid4().hex[:12]}"
        user_id = auth_repository.create_user(username, hash_password("viewer-test-password"), "viewer")
        try:
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            login_request = urllib.request.Request(
                self.base + "/api/auth/login",
                data=json.dumps({"username": username, "password": "viewer-test-password"}).encode(),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with opener.open(login_request, timeout=5) as response:
                csrf_token = json.loads(response.read())["csrf_token"]
            command_request = urllib.request.Request(
                self.base + "/api/clients/not-present/commands",
                data=json.dumps({"command_type": "PING_TEST"}).encode(),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf_token,
                },
            )
            try:
                with opener.open(command_request, timeout=5):
                    status = 200
            except urllib.error.HTTPError as error:
                status = error.code
            self.assertEqual(status, 403)
        finally:
            with db.transaction() as cur:
                cur.execute("DELETE FROM auth_users WHERE user_id = %s", (user_id,))

    def test_viewer_cannot_manage_processes(self):
        username = f"viewer_process_{uuid.uuid4().hex[:12]}"
        user_id = auth_repository.create_user(username, hash_password("viewer-test-password"), "viewer")
        try:
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            login_request = urllib.request.Request(
                self.base + "/api/auth/login",
                data=json.dumps({"username": username, "password": "viewer-test-password"}).encode(),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with opener.open(login_request, timeout=5) as response:
                csrf_token = json.loads(response.read())["csrf_token"]
            command_request = urllib.request.Request(
                self.base + f"/api/clients/{urllib.parse.quote(CLIENT_ID, safe='')}/commands",
                data=json.dumps({"command_type": "LIST_PROCESSES"}).encode(),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf_token,
                },
            )
            try:
                with opener.open(command_request, timeout=5):
                    status = 200
            except urllib.error.HTTPError as error:
                status = error.code
            self.assertEqual(status, 403)
        finally:
            with db.transaction() as cur:
                cur.execute("DELETE FROM auth_users WHERE user_id = %s", (user_id,))

    def test_health(self):
        status, body = self.http("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(body["database"])
        self.assertEqual(body["status"], "ok")

    def test_tc09_clients_and_metrics(self):
        sock = self.connect_agent()
        try:
            cid = urllib.parse.quote(CLIENT_ID, safe="")
            status, clients = self.http("GET", "/api/clients")
            self.assertEqual(status, 200)
            mine = [c for c in clients if c["client_id"] == CLIENT_ID][0]
            self.assertEqual(mine["status"], "Online")
            self.assertTrue(mine["last_seen"].endswith("Z"))

            status, detail = self.http("GET", f"/api/clients/{cid}")
            self.assertEqual((status, detail["hostname"]), (200, "PC-LAB-01"))

            status, metrics = self.http("GET", f"/api/clients/{cid}/metrics?limit=5")
            self.assertEqual(status, 200)
            self.assertEqual(metrics[0]["cpu_usage"], 12.5)

            status, _ = self.http("GET", f"/api/clients/{cid}/metrics?limit=100000")
            self.assertEqual(status, 422)  # vượt giới hạn truy vấn

            status, summary = self.http("GET", "/api/summary")
            self.assertEqual(status, 200)
            self.assertEqual(summary["total"], summary["online"] + summary["offline"])
            status, _ = self.http("GET", "/api/clients?status=Online")
            self.assertEqual(status, 200)
            status, _ = self.http("GET", "/api/clients?status=bogus")
            self.assertEqual(status, 422)
        finally:
            sock.close()

    def test_unknown_client_is_404(self):
        self.assertEqual(self.http("GET", "/api/clients/TEST:none")[0], 404)
        self.assertEqual(self.http("GET", "/api/clients/TEST:none/metrics")[0], 404)
        self.assertEqual(self.http("POST", "/api/clients/TEST:none/commands", {})[0], 404)

    def test_disallowed_command_is_rejected(self):
        sock = self.connect_agent()
        try:
            cid = urllib.parse.quote(CLIENT_ID, safe="")
            status, _ = self.http("POST", f"/api/clients/{cid}/commands",
                                  {"command_type": "SHUTDOWN"})
            self.assertEqual(status, 422)
        finally:
            sock.close()

    def test_command_to_offline_client_is_409_and_recorded(self):
        sock = self.connect_agent()
        sock.close()
        cid = urllib.parse.quote(CLIENT_ID, safe="")
        self.wait_for(lambda: self.http("GET", f"/api/clients/{cid}")[1]["status"] == "Offline")
        status, _ = self.http("POST", f"/api/clients/{cid}/commands", {"command_type": "PING_TEST"})
        self.assertEqual(status, 409)
        _, history = self.http("GET", f"/api/commands?client_id={cid}")
        self.assertEqual(history[0]["status"], "FAILED")

    def test_tc11_ping_test_roundtrip(self):
        sock = self.connect_agent()
        try:
            cid = urllib.parse.quote(CLIENT_ID, safe="")
            status, created = self.http("POST", f"/api/clients/{cid}/commands",
                                        {"command_type": "PING_TEST"})
            self.assertEqual((status, created["status"]), (202, "PENDING"))

            sock.settimeout(5)
            line = sock.makefile("rb").readline()
            command = json.loads(line)
            self.assertEqual(command["type"], "command")
            self.assertEqual(command["data"]["command_type"], "PING_TEST")

            reply = {"type": "command_result", "data": {
                "client_id": CLIENT_ID, "command_id": command["data"]["command_id"],
                "status": "SUCCESS", "result_message": "pong", "exit_code": 0}}
            sock.sendall((json.dumps(reply) + "\n").encode())
            self.wait_for(lambda: self.http("GET", "/api/commands/" + created["command_id"])[1]["status"] == "SUCCESS")
            _, done = self.http("GET", "/api/commands/" + created["command_id"])
            self.assertEqual((done["result_message"], done["exit_code"]), ("pong", 0))
        finally:
            sock.close()

    def test_process_commands_use_admin_session_and_return_agent_inventory(self):
        sock = self.connect_agent()
        cid = urllib.parse.quote(CLIENT_ID, safe="")
        path = f"/api/clients/{cid}/commands"
        status, created = self.http(
            "POST",
            path,
            {"command_type": "LIST_PROCESSES", "parameter": {}},
        )
        self.assertEqual((status, created["status"]), (202, "PENDING"))

        sock.settimeout(5)
        command = json.loads(sock.makefile("rb").readline())
        self.assertEqual(command["data"]["command_type"], "LIST_PROCESSES")
        inventory = {"processes": [{"pid": 42, "name": "editor.exe", "status": "running"}]}
        reply = {
            "type": "command_result",
            "data": {
                "client_id": CLIENT_ID,
                "command_id": command["data"]["command_id"],
                "status": "SUCCESS",
                "result_message": json.dumps(inventory),
                "exit_code": 0,
            },
        }
        sock.sendall((json.dumps(reply) + "\n").encode())
        self.wait_for(lambda: self.http("GET", f"/api/commands/{created['command_id']}")[1]["status"] == "SUCCESS")
        _, result = self.http("GET", f"/api/commands/{created['command_id']}")
        self.assertEqual(json.loads(result["result_message"]), inventory)
        sock.close()

    def test_process_commands_require_server_configuration(self):
        old_token = os.environ.pop("PROCESS_CONTROL_TOKEN", None)
        try:
            cid = urllib.parse.quote(CLIENT_ID, safe="")
            status, _ = self.http(
                "POST",
                f"/api/clients/{cid}/commands",
                {"command_type": "LIST_PROCESSES", "parameter": {}},
            )
            self.assertEqual(status, 503)
        finally:
            if old_token is not None:
                os.environ["PROCESS_CONTROL_TOKEN"] = old_token

    def test_process_termination_rejects_invalid_pid(self):
        cid = urllib.parse.quote(CLIENT_ID, safe="")
        status, _ = self.http(
            "POST",
            f"/api/clients/{cid}/commands",
            {
                "command_type": "TERMINATE_PROCESS",
                "parameter": {"pid": True, "process_name": "editor.exe"},
            },
        )
        self.assertEqual(status, 422)

    def test_process_group_rejects_duplicate_pids(self):
        cid = urllib.parse.quote(CLIENT_ID, safe="")
        status, _ = self.http(
            "POST",
            f"/api/clients/{cid}/commands",
            {
                "command_type": "TERMINATE_PROCESS_GROUP",
                "parameter": {"pids": [42, 42], "process_name": "Zalo.exe"},
            },
        )
        self.assertEqual(status, 422)

class TestWebSocket(ApiTestCase):
    def test_metric_event_is_pushed(self):
        try:
            from websockets.sync.client import connect
        except ImportError:
            self.skipTest("chưa cài websockets (pip install \"uvicorn[standard]\")")
        cookie = next(item.value for item in self.cookie_jar if item.name == "lan_monitor_session")
        with connect(
            self.ws_url,
            open_timeout=5,
            additional_headers={"Cookie": f"lan_monitor_session={cookie}"},
        ) as ws:
            self.wait_for(lambda: self.http("GET", "/api/health")[1]["websocket_clients"] >= 1)
            sock = self.connect_agent()
            try:
                kinds = set()
                deadline = time.time() + 5
                while time.time() < deadline and "metric_updated" not in kinds:
                    message = json.loads(ws.recv(timeout=5))
                    if message["data"].get("client_id") == CLIENT_ID:
                        kinds.add(message["type"])
                self.assertIn("client_online", kinds)
                self.assertIn("metric_updated", kinds)
            finally:
                sock.close()


if __name__ == "__main__":
    unittest.main()
