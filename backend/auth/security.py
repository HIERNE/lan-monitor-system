"""Password and opaque session-token helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets

PASSWORD_SCHEME = "pbkdf2_sha256"
PASSWORD_ITERATIONS = 600_000
PASSWORD_SALT_BYTES = 16
SESSION_TOKEN_BYTES = 32


def validate_password(password: str) -> None:
    if not isinstance(password, str) or len(password) < 12:
        raise ValueError("Mật khẩu phải có ít nhất 12 ký tự")
    if len(password) > 256:
        raise ValueError("Mật khẩu không được vượt quá 256 ký tự")


def hash_password(password: str) -> str:
    validate_password(password)
    salt = secrets.token_bytes(PASSWORD_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )
    return f"{PASSWORD_SCHEME}${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iterations_text, salt_hex, digest_hex = encoded.split("$", 3)
        iterations = int(iterations_text)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (AttributeError, TypeError, ValueError):
        return False

    if (
        scheme != PASSWORD_SCHEME
        or not 100_000 <= iterations <= 1_000_000
        or len(salt) != PASSWORD_SALT_BYTES
        or len(expected) != hashlib.sha256().digest_size
    ):
        return False

    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def burn_password_check(password: str) -> None:
    hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        b"lan-monitor-invalid-user",
        PASSWORD_ITERATIONS,
    )


def new_session_token() -> str:
    return secrets.token_urlsafe(SESSION_TOKEN_BYTES)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(submitted: str, expected: str) -> bool:
    return hmac.compare_digest(submitted, expected)
