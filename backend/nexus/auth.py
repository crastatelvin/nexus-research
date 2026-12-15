"""Authentication primitives: salted PBKDF2 password hashing + session tokens.

Deliberately dependency-light (stdlib only):
- Passwords: PBKDF2-HMAC-SHA256, 600k iterations, per-password random salt.
- Sessions: 256-bit opaque tokens; only their SHA-256 hash is stored, so a
  DB leak does not leak live sessions, and logout revokes server-side.
- CSRF: double-submit cookie pair (see api.py).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

ITERATIONS = 600_000
SESSION_COOKIE = "nexus_session"
CSRF_COOKIE = "nexus_csrf"
CSRF_HEADER = "x-csrf-token"
SESSION_TTL_SECONDS = 30 * 24 * 3600


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        ITERATIONS,
        base64.b64encode(salt).decode(),
        base64.b64encode(digest).decode(),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_b64, digest_b64 = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(iterations))
    except Exception:  # noqa: BLE001 - malformed stored hash
        return False
    return hmac.compare_digest(candidate, expected)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)
