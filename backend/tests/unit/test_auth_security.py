import unittest
from unittest.mock import patch

from fastapi import HTTPException, Response
from starlette.requests import Request

from backend.api.routes.auth import _set_session_cookie
from backend.auth.dependencies import require_roles
from backend.auth.security import hash_password, token_digest, tokens_match, verify_password


def make_request(cookie=None, csrf=None):
    headers = []
    if cookie is not None:
        headers.append((b"cookie", f"lan_monitor_session={cookie}".encode("latin-1")))
    if csrf is not None:
        headers.append((b"x-csrf-token", csrf.encode("ascii")))
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/test",
            "raw_path": b"/test",
            "query_string": b"",
            "headers": headers,
            "server": ("test", 80),
            "client": ("127.0.0.1", 1234),
        }
    )


class TestAuthSecurity(unittest.TestCase):
    def test_secure_sessions_allow_cross_origin_desktop_cookie(self):
        response = Response()
        with patch("backend.api.routes.auth.session_cookie_secure", return_value=True):
            _set_session_cookie(response, "opaque-token", 8)
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("samesite=none", cookie)
        self.assertIn("secure", cookie)

        response = Response()
        with patch("backend.api.routes.auth.session_cookie_secure", return_value=False):
            _set_session_cookie(response, "opaque-token", 8)
        self.assertIn("samesite=lax", response.headers["set-cookie"].lower())
        self.assertNotIn("; secure", response.headers["set-cookie"].lower())

    def test_password_hash_is_salted_and_verified(self):
        first = hash_password("a-long-test-password")
        second = hash_password("a-long-test-password")
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password("a-long-test-password", first))
        self.assertFalse(verify_password("incorrect-password", first))
        self.assertFalse(verify_password("password", "malformed"))

    def test_session_digest_and_csrf_comparison(self):
        self.assertEqual(len(token_digest("opaque-token")), 64)
        self.assertEqual(len(token_digest("invalid-\u00e9")), 64)
        self.assertTrue(tokens_match("same-token", "same-token"))
        self.assertFalse(tokens_match("different", "same-token"))

    def test_role_dependency_requires_session_and_role(self):
        request = make_request()
        with self.assertRaises(HTTPException) as missing:
            require_roles("viewer")(request)
        self.assertEqual(missing.exception.status_code, 401)

        session = {
            "user_id": 7,
            "username": "read_only",
            "role": "viewer",
            "csrf_token": "csrf-value",
        }
        with patch("backend.auth.dependencies.repository.get_active_session", return_value=session):
            user = require_roles("viewer")(make_request("opaque-token"))
            self.assertEqual(user.username, "read_only")
            with self.assertRaises(HTTPException) as denied:
                require_roles("operator")(make_request("opaque-token"))
            self.assertEqual(denied.exception.status_code, 403)
            with self.assertRaises(HTTPException) as bad_csrf:
                require_roles("viewer", csrf=True)(make_request("opaque-token", "wrong"))
            self.assertEqual(bad_csrf.exception.status_code, 403)
            self.assertEqual(
                require_roles("viewer", csrf=True)(make_request("opaque-token", "csrf-value")).role,
                "viewer",
            )


if __name__ == "__main__":
    unittest.main()
