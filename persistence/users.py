"""User accounts with salted PBKDF2 password hashes (standard library only)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re

from persistence import db

_ITERATIONS = 240_000
_USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
MIN_PASSWORD_LENGTH = 8


def hash_password(password: str, salt: bytes | None = None, iterations: int = _ITERATIONS) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations, base64.b64encode(salt).decode(), base64.b64encode(digest).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_b64, digest_b64 = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def normalize_username(username: str) -> str:
    return (username or "").strip().lower()


def register(username: str, password: str) -> dict:
    name = normalize_username(username)
    if not _USERNAME_RE.match(name):
        raise ValueError("Username must be 3-32 characters: letters, digits, '_', '-' or '.'.")
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if db.fetch_one("SELECT id FROM sqa_users WHERE username = %s", (name,)):
        raise ValueError("That username is already taken.")
    now = db.utcnow()
    _, user_id = db.execute(
        "INSERT INTO sqa_users (username, password_hash, created_at, last_login_at) "
        "VALUES (%s, %s, %s, %s)",
        (name, hash_password(password), now, now),
    )
    return {"id": int(user_id or 0), "username": name}


def authenticate(username: str, password: str) -> dict | None:
    row = db.fetch_one(
        "SELECT id, username, password_hash FROM sqa_users WHERE username = %s",
        (normalize_username(username),),
    )
    # Hash anyway when the user is unknown so timing does not reveal valid names.
    stored = row["password_hash"] if row else hash_password("x", b"0" * 16)
    if not verify_password(password or "", stored) or not row:
        return None
    db.execute("UPDATE sqa_users SET last_login_at = %s WHERE id = %s", (db.utcnow(), row["id"]))
    return {"id": int(row["id"]), "username": row["username"]}


def get_or_create_local_user() -> dict:
    """Single-user mode (AUTH_ENABLED=false): an account nobody can log into."""
    row = db.fetch_one("SELECT id, username FROM sqa_users WHERE username = %s", ("local",))
    if row:
        return {"id": int(row["id"]), "username": row["username"]}
    return register("local", base64.b64encode(os.urandom(24)).decode())
