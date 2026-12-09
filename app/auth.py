"""Authentication helpers and SQLite user store for POPO API."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

Role = Literal["admin", "captain"]

DEFAULT_TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
DEFAULT_ADMIN_EMAIL = "admin@port.kr"
DEFAULT_ADMIN_PASSWORD = "admin1234!"
DEFAULT_ADMIN_NAME = "항만총괄관리자"
_DEV_FALLBACK_SECRET = "popo-dev-only-secret-change-in-production"

USERS_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'captain')),
    vessel_mmsi INTEGER,
    created_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_users_email ON users (email);
CREATE TABLE IF NOT EXISTS captain_vessel_bindings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    mmsi INTEGER NOT NULL
);
"""


@dataclass(frozen=True)
class UserRecord:
    id: int
    email: str
    password_hash: str
    name: str
    role: Role
    vessel_mmsi: int | None
    created_at_utc: str


class DuplicateEmailError(Exception):
    """Raised when attempting to register an email that already exists."""


class TokenError(Exception):
    """Raised when a JWT token is malformed, expired, or has an invalid signature."""


def get_auth_secret(override: str | None = None) -> str:
    if override:
        return override
    env_secret = os.environ.get("POPO_AUTH_SECRET", "").strip()
    return env_secret or _DEV_FALLBACK_SECRET


def get_operational_auth_secret(override: str | None = None) -> str | None:
    secret = get_auth_secret(override)
    return None if secret == _DEV_FALLBACK_SECRET else secret


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, hash_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except ValueError:
        return False
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return hmac.compare_digest(derived, expected)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token(
    *,
    user_id: int,
    email: str,
    role: Role,
    secret: str,
    now: datetime | None = None,
    ttl_seconds: int = DEFAULT_TOKEN_TTL_SECONDS,
) -> str:
    issued_at = now or datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(seconds=ttl_seconds)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded_header = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    encoded_payload = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{encoded_header}.{encoded_payload}.{_b64url_encode(signature)}"


def decode_access_token(
    token: str,
    *,
    secret: str,
    now: datetime | None = None,
) -> dict[str, object]:
    parts = token.split(".")
    if len(parts) != 3:
        raise TokenError("Invalid token format")
    encoded_header, encoded_payload, encoded_sig = parts
    signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(encoded_sig)
        header = json.loads(_b64url_decode(encoded_header))
        payload = json.loads(_b64url_decode(encoded_payload))
    except (ValueError, json.JSONDecodeError) as exc:
        raise TokenError("Malformed token") from exc

    if not hmac.compare_digest(actual_sig, expected_sig):
        raise TokenError("Invalid token signature")
    if header.get("alg") != "HS256":
        raise TokenError("Unsupported token algorithm")

    current_ts = int((now or datetime.now(timezone.utc)).timestamp())
    exp = payload.get("exp")
    if not isinstance(exp, int) or current_ts >= exp:
        raise TokenError("Token expired")
    if not isinstance(payload.get("sub"), str):
        raise TokenError("Missing subject")
    return payload


class UserStore:
    """SQLite persistence for registered users."""

    def __init__(self, path: str | Path):
        self._path = str(path)
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(USERS_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @staticmethod
    def _to_record(row: sqlite3.Row) -> UserRecord:
        return UserRecord(
            id=int(row["id"]),
            email=str(row["email"]),
            password_hash=str(row["password_hash"]),
            name=str(row["name"]),
            role=str(row["role"]),  # type: ignore[arg-type]
            vessel_mmsi=int(row["vessel_mmsi"]) if row["vessel_mmsi"] is not None else None,
            created_at_utc=str(row["created_at_utc"]),
        )

    def create_user(
        self,
        *,
        email: str,
        password: str,
        name: str,
        role: Role,
        vessel_mmsi: int | None = None,
        created_at: datetime | None = None,
    ) -> UserRecord:
        normalized_email = email.strip().lower()
        created_iso = (created_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        password_hash = hash_password(password)
        try:
            with closing(self._connect()) as conn, conn:
                cursor = conn.execute(
                    """
                    INSERT INTO users (email, password_hash, name, role, vessel_mmsi, created_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (normalized_email, password_hash, name.strip(), role, vessel_mmsi, created_iso),
                )
                user_id = cursor.lastrowid
                row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        except sqlite3.IntegrityError as exc:
            raise DuplicateEmailError(normalized_email) from exc
        assert row is not None
        return self._to_record(row)

    def get_by_email(self, email: str) -> UserRecord | None:
        normalized_email = email.strip().lower()
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (normalized_email,)).fetchone()
        return self._to_record(row) if row is not None else None

    def get_by_id(self, user_id: int) -> UserRecord | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._to_record(row) if row is not None else None

    def list_users(self) -> list[UserRecord]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
        return [self._to_record(row) for row in rows]

    def update_role(
        self,
        user_id: int,
        *,
        role: Role,
        vessel_mmsi: int | None = None,
    ) -> UserRecord | None:
        with closing(self._connect()) as conn, conn:
            existing = conn.execute("SELECT vessel_mmsi FROM users WHERE id = ?", (user_id,)).fetchone()
            if existing is None:
                return None

            if role == "captain":
                resolved_mmsi = vessel_mmsi
                if resolved_mmsi is None:
                    resolved_mmsi = (
                        int(existing["vessel_mmsi"]) if existing["vessel_mmsi"] is not None else None
                    )
                if resolved_mmsi is None:
                    binding = conn.execute(
                        "SELECT mmsi FROM captain_vessel_bindings WHERE user_id = ?", (user_id,)
                    ).fetchone()
                    if binding is not None:
                        resolved_mmsi = int(binding["mmsi"])
                conn.execute(
                    "UPDATE users SET role = ?, vessel_mmsi = ? WHERE id = ?",
                    (role, resolved_mmsi, user_id),
                )
                if resolved_mmsi is not None:
                    conn.execute(
                        "INSERT OR REPLACE INTO captain_vessel_bindings (user_id, mmsi) VALUES (?, ?)",
                        (user_id, resolved_mmsi),
                    )
            else:
                conn.execute(
                    "UPDATE users SET role = ?, vessel_mmsi = NULL WHERE id = ?",
                    (role, user_id),
                )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._to_record(row) if row is not None else None

    def ensure_default_admin(
        self,
        *,
        email: str | None = None,
        password: str | None = None,
        name: str = DEFAULT_ADMIN_NAME,
        created_at: datetime | None = None,
    ) -> UserRecord | None:
        """Ensure at least one admin account exists; no-op if any admin is already present."""
        with closing(self._connect()) as conn:
            existing_admin = conn.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
        if existing_admin is not None:
            return None

        resolved_email = (
            email or os.environ.get("POPO_ADMIN_EMAIL", "")
        ).strip().lower() or DEFAULT_ADMIN_EMAIL
        resolved_password = (
            password or os.environ.get("POPO_ADMIN_PASSWORD", "").strip() or DEFAULT_ADMIN_PASSWORD
        )
        existing_user = self.get_by_email(resolved_email)
        if existing_user is not None:
            return self.update_role(existing_user.id, role="admin")
        return self.create_user(
            email=resolved_email,
            password=resolved_password,
            name=name,
            role="admin",
            created_at=created_at,
        )
