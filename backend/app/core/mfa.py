"""Time-based one-time passwords (RFC 6238), recovery codes and encryption of the shared secret."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
import uuid
from urllib.parse import quote

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings
from app.core.security import sha256_hex

STEP_SECONDS = 30
RECOVERY_CODES = 10
_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # no letters or digits that look alike


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def current_step() -> int:
    return int(time.time()) // STEP_SECONDS


def matching_step(secret: str, code: str, after: int | None) -> int | None:
    """The time step a code belongs to, one step of clock drift either way. Steps up to `after` were already
    used and are refused, so a code someone watched being typed cannot be used again."""
    now, found = current_step(), None
    for step in (now - 1, now, now + 1):
        if hmac.compare_digest(code_at(secret, step), code) and (after is None or step > after):
            found = step
    return found


def otpauth_uri(secret: str, email: str) -> str:
    issuer = quote(get_settings().app_name)
    return f"otpauth://totp/{issuer}:{quote(email)}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period={STEP_SECONDS}"


def new_recovery_codes() -> list[str]:
    """About 78 bits each, so an unsalted hash is safe to store."""
    raw = ("".join(secrets.choice(_ALPHABET) for _ in range(16)) for _ in range(RECOVERY_CODES))
    return ["-".join(c[i:i + 4] for i in range(0, 16, 4)) for c in raw]


def normalise(code: str) -> str:
    return "".join(c for c in code.upper() if c.isalnum())


def recovery_hash(code: str) -> str:
    return sha256_hex(normalise(code))


def _cipher() -> AESGCM:
    s = get_settings()
    key = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"fraudshield/mfa-secret/v1").derive(
        (s.encryption_key or s.jwt_secret).encode())
    return AESGCM(key)


def encrypt(secret: str, user_id: uuid.UUID) -> str:
    """Bound to the user, so a stored value copied onto another account does not decrypt."""
    nonce = os.urandom(12)
    return base64.b64encode(nonce + _cipher().encrypt(nonce, secret.encode(), user_id.bytes)).decode()


def decrypt(stored: str, user_id: uuid.UUID) -> str:
    raw = base64.b64decode(stored)
    try:
        return _cipher().decrypt(raw[:12], raw[12:], user_id.bytes).decode()
    except InvalidTag as exc:
        raise RuntimeError("A two-factor secret could not be decrypted; was FS_ENCRYPTION_KEY changed?") from exc
