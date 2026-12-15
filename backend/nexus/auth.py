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


# -- secret encryption for BYOK provider keys ------------------------------- #
def _fernet(secret: str):
    from cryptography.fernet import Fernet
    try:
        return Fernet(secret.encode())
    except Exception:  # noqa: BLE001 - any passphrase becomes a stable 32-byte key
        import base64 as _b64
        return Fernet(_b64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def resolve_secret_key(settings) -> str:
    """Env NEXUS_SECRET_KEY wins; otherwise a generated key file next to the DB."""
    env_key = getattr(settings, "secret_key", "") or ""
    if env_key:
        return env_key
    from pathlib import Path
    key_path = Path(settings.db_path).parent / "secret.key"
    try:
        if key_path.exists():
            value = key_path.read_text().strip()
            if value:
                return value
    except Exception:  # noqa: BLE001
        pass
    from cryptography.fernet import Fernet
    value = Fernet.generate_key().decode()
    try:
        key_path.parent.mkdir(parents=True, exist_ok=True)
        key_path.write_text(value)
        key_path.chmod(0o600)
    except Exception:  # noqa: BLE001 - ephemeral fallback still works this process
        pass
    return value


def encrypt_secret(plain: str, secret: str) -> str:
    return _fernet(secret).encrypt(plain.encode()).decode()


def decrypt_secret(token: str, secret: str) -> str:
    from cryptography.fernet import InvalidToken
    try:
        return _fernet(secret).decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("stored secret cannot be decrypted (secret key changed?)") from exc
