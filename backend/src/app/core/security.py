"""Security utilities: Argon2id password hashing, JWT Access/Refresh tokens, Fernet secret encryption."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken
from pwdlib import PasswordHash

from app.core.config import settings

_password_hasher = PasswordHash.recommended()

EMPLOYEE_ID_RE = re.compile(r"^(EMP|ADM)-\d{6}$")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_-]{3,50}$")
SPECIAL_CHAR_RE = re.compile(r"""[!@#$%^&*()_+\-=\[\]{};:'",.<>/?\\|]""")
MASK_CHAR = "•"


# ── Password hashing (Argon2id) ───────────────────────────────────────────


def hash_password_sync(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password_sync(password: str, hashed: str) -> bool:
    try:
        return bool(_password_hasher.verify(password, hashed))
    except Exception:
        return False


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(hash_password_sync, password)


async def verify_password(password: str, hashed: str) -> bool:
    return await asyncio.to_thread(verify_password_sync, password, hashed)


def validate_password_policy(password: str) -> str | None:
    """Return error message if password violates policy, else None."""
    if len(password) < 8 or len(password) > 128:
        return "密码长度需在 8-128 个字符之间"
    if not any(c.islower() for c in password):
        return "密码必须包含小写字母"
    if not any(c.isupper() for c in password):
        return "密码必须包含大写字母"
    if not any(c.isdigit() for c in password):
        return "密码必须包含数字"
    if not SPECIAL_CHAR_RE.search(password):
        return "密码必须包含至少一个特殊字符"
    return None


def validate_employee_id(eid: str) -> bool:
    return bool(EMPLOYEE_ID_RE.match(eid))


def generate_employee_id(prefix: str = "EMP") -> str:
    suffix = "".join(str(secrets.randbelow(10)) for _ in range(6))
    return f"{prefix}-{suffix}"


def generate_strong_password(length: int = 12) -> str:
    lower = "abcdefghijklmnopqrstuvwxyz"
    upper = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    digits = "0123456789"
    special = "!@#$%^&*()_+-=[]{};:,.?"
    pool = lower + upper + digits + special
    length = max(8, length)
    chars = [
        secrets.choice(lower),
        secrets.choice(upper),
        secrets.choice(digits),
        secrets.choice(special),
        *(secrets.choice(pool) for _ in range(length - 4)),
    ]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


# ── JWT Access & Refresh tokens ───────────────────────────────────────────


def create_access_token(user: dict[str, Any], jti: str | None = None) -> tuple[str, str, int]:
    """Return (token, jti, expires_in_seconds)."""
    now = datetime.now(UTC)
    token_jti = jti or str(uuid.uuid4())
    ttl = settings.access_token_expire_minutes * 60
    payload = {
        "type": "access",
        "jti": token_jti,
        "sub": user["id"],
        "user_id": user["id"],
        "username": user["username"],
        "role": user["role"],
        "is_super_admin": user.get("is_super_admin", False),
        "permissions": user.get("permissions", []),
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    encoded = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, token_jti, ttl


def create_refresh_token(user_id: str, jti: str | None = None) -> tuple[str, str, int]:
    """Return (token, jti, expires_in_seconds)."""
    now = datetime.now(UTC)
    token_jti = jti or str(uuid.uuid4())
    ttl = settings.refresh_token_expire_days * 86400
    payload = {
        "type": "refresh",
        "jti": token_jti,
        "sub": user_id,
        "user_id": user_id,
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    encoded = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, token_jti, ttl


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any] | None:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "iat", "sub", "jti", "type"]},
        )
        if expected_type and payload.get("type") != expected_type:
            return None
        return payload
    except jwt.PyJWTError:
        return None


def hash_token_jti(jti: str) -> str:
    return hashlib.sha256(jti.encode("utf-8")).hexdigest()


# ── Fernet encryption for secrets stored in DB ────────────────────────────


def _get_fernet() -> Fernet:
    raw = settings.encryption_key.strip() or settings.jwt_secret_key
    derived = base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())
    return Fernet(derived)


def encrypt_secret(value: str) -> str:
    if not value:
        return ""
    if value.startswith("enc::"):
        return value
    token = _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")
    return f"enc::{token}"


def decrypt_secret(value: str) -> str:
    if not value:
        return ""
    if not value.startswith("enc::"):
        return value
    try:
        return _get_fernet().decrypt(value[5:].encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def mask_secret(value: str) -> str:
    if not value:
        return ""
    plain = decrypt_secret(value)
    if not plain:
        return ""
    if len(plain) <= 8:
        return MASK_CHAR * 8
    return f"{plain[:4]}{MASK_CHAR * 6}{plain[-4:]}"


def is_masked(value: str | None) -> bool:
    return bool(value and MASK_CHAR in value)


# ── API Keys (SHA-256 hashed, shown once at issuance) ─────────────────────

API_KEY_PREFIX = "sk-ent-"


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Return (raw_secret, display_prefix, key_hash)."""
    raw_secret = f"{API_KEY_PREFIX}{secrets.token_hex(20)}"
    display_prefix = f"{raw_secret[:13]}{MASK_CHAR * 4}"
    return raw_secret, display_prefix, hash_api_key(raw_secret)

