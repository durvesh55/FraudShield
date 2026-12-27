"""Keeps evidence and model files in the database too, for hosts whose disk is wiped at every restart.

Off unless FS_FILE_STORE=database. The disk then works as a cache: a missing file is written back before use.
Loading a model file can execute code, so each copy is signed with a key that is not in the database, and a copy
with a wrong signature is never written back.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import StoredFile

log = get_logger("fraudshield.files")


def _name(path: Path) -> str:
    return path.relative_to(get_settings().data_dir).as_posix()


def _sign(name: str, content: bytes) -> str:
    s = get_settings()
    key = hashlib.sha256(b"stored-files:" + (s.encryption_key or s.jwt_secret).encode()).digest()
    return hmac.new(key, name.encode() + b"\0" + content, hashlib.sha256).hexdigest()


async def keep(db: AsyncSession, org_id: uuid.UUID, path: Path) -> None:
    """Store a copy in the caller's transaction."""
    if get_settings().file_store != "database":
        return
    name, content = _name(path), await asyncio.to_thread(path.read_bytes)
    db.add(StoredFile(organization_id=org_id, path=name, content=content, signature=_sign(name, content)))
    await db.flush()


async def restore(db: AsyncSession, path: Path) -> None:
    """Write the stored copy back if the file is not on disk. A file that is there is never replaced."""
    if get_settings().file_store != "database" or await asyncio.to_thread(path.exists):
        return
    name = _name(path)
    row = (await db.execute(select(StoredFile.content, StoredFile.signature).where(StoredFile.path == name))).first()
    if row is None:
        return
    if not hmac.compare_digest(_sign(name, row.content), row.signature):
        log.error("stored file has a wrong signature", extra={"fields": {"path": name}})
        return
    await asyncio.to_thread(_write, path, row.content)


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.part")
    part.write_bytes(content)
    part.replace(path)  # readers see the whole file or none
