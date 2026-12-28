"""Password hashing (Argon2id), JWT access tokens and opaque refresh tokens."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

# OWASP-recommended Argon2id parameters (m=19 MiB, t=2, p=1) are the floor; we use slightly higher.
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")

COMMON_PASSWORDS = {
    "password", "password123", "123456789012", "qwertyuiop12", "letmein12345", "welcome12345",
    "admin1234567", "changeme1234", "iloveyou1234", "fraudshield1",
}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-work verification; also runs against a dummy hash when the user is unknown."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def validate_password_strength(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters")
    if password.lower() in COMMON_PASSWORDS:
        raise ValueError("Password is too common")
    classes = sum([any(c.islower() for c in password), any(c.isupper() for c in password),
                   any(c.isdigit() for c in password), any(not c.isalnum() for c in password)])
    if classes < 3:
        raise ValueError("Password must mix at least three of: lowercase, uppercase, digits, symbols")


def create_access_token(*, user_id: uuid.UUID, org_id: uuid.UUID, role: str,
                        session_id: uuid.UUID, demo: bool = False) -> tuple[str, int]:
    s = get_settings()
    now = datetime.now(UTC)
    ttl = s.access_token_ttl_minutes * 60
    claims: dict[str, Any] = {
        "sub": str(user_id), "org": str(org_id), "role": role, "sid": str(session_id),
        "iss": s.jwt_issuer, "aud": s.jwt_audience,
        "iat": int(now.timestamp()), "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
        "jti": uuid.uuid4().hex, "typ": "access",
    }
    if demo:
        claims["demo"] = True
    return jwt.encode(claims, s.jwt_secret, algorithm="HS256"), ttl


def decode_access_token(token: str) -> dict[str, Any]:
    s = get_settings()
    claims = jwt.decode(token, s.jwt_secret, algorithms=["HS256"], audience=s.jwt_audience,
                        issuer=s.jwt_issuer, options={"require": ["exp", "iat", "sub", "org", "jti", "sid"]})
    if claims.get("typ") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return claims


DEMO_PREFIX = "demo."


def new_refresh_token(demo: bool = False) -> str:
    """The prefix marks a session opened without a password. It is part of what is hashed and looked up, so a
    visitor who removes it only has an unknown token."""
    return (DEMO_PREFIX if demo else "") + secrets.token_urlsafe(48)


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def sha256_hex(value: str | bytes) -> str:
    data = value.encode() if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()
