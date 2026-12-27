"""Private evidence storage: validated on upload, hashed, re-verifiable, never served statically."""

from __future__ import annotations

import asyncio
import hashlib
import re
import unicodedata
import uuid
from pathlib import Path

import filetype
from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal
from app.core.config import get_settings
from app.core.errors import AppError, NotFound
from app.db.base import utcnow
from app.models import Evidence, Incident
from app.services import audit, files, incidents

BINARY = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}
TEXT = {"csv": "text/csv", "txt": "text/plain", "json": "application/json", "eml": "message/rfc822",
        "log": "text/plain"}
CHUNK = 1024 * 1024


def safe_filename(name: str | None) -> str:
    base = unicodedata.normalize("NFKC", name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r"[\x00-\x1f\x7f\"<>|:*?\u202a-\u202e\u2066-\u2069]", "", base).strip(" .")
    if not base or "." not in base:
        raise AppError("The file needs a name with an extension", code="invalid_file", status_code=422)
    stem, ext = base.rsplit(".", 1)
    return f"{stem[:200]}.{ext[:10]}"


def detect_mime(name: str, head: bytes) -> str:
    """The extension must be allowed AND agree with the actual content."""
    ext = name.rsplit(".", 1)[-1].lower()
    kind = filetype.guess(head)
    if ext in BINARY:
        if kind is None or kind.mime != BINARY[ext]:
            raise AppError("File content does not match its extension", code="invalid_file", status_code=422)
        return BINARY[ext]
    if ext in TEXT:
        if kind is not None or b"\x00" in head:
            raise AppError("File content does not match its extension", code="invalid_file", status_code=422)
        return TEXT[ext]
    raise AppError(f"File type .{ext} is not accepted", code="unsupported_file_type", status_code=415,
                   details={"allowed": sorted({*BINARY, *TEXT})})


def _path(e: Evidence) -> Path:
    return get_settings().evidence_dir / str(e.organization_id) / e.storage_key


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


async def upload(db: AsyncSession, who: Principal, incident_id: uuid.UUID, file: UploadFile,
                 description: str) -> tuple[Evidence, str]:
    incident = await incidents.get(db, incident_id, lock=True)
    incidents.ensure_editable(incident)
    name = safe_filename(file.filename)
    head = await file.read(8192)
    if not head:
        raise AppError("The file is empty", code="invalid_file", status_code=422)
    mime = detect_mime(name, head)
    limit = get_settings().max_upload_mb * 1024 * 1024

    row = Evidence(id=uuid.uuid4(), organization_id=who.org_id, incident_id=incident.id, original_filename=name,
                   storage_key=uuid.uuid4().hex, mime_type=mime, size_bytes=0, sha256="", uploaded_by=who.user_id,
                   description=description, verification_status="verified", last_verified_at=utcnow())
    path = _path(row)
    await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
    digest, size, chunk = hashlib.sha256(), 0, head
    try:
        with path.open("xb") as out:
            while chunk:
                size += len(chunk)
                if size > limit:
                    raise AppError(f"File exceeds the {get_settings().max_upload_mb} MB limit",
                                   code="file_too_large", status_code=413)
                digest.update(chunk)
                await asyncio.to_thread(out.write, chunk)
                chunk = await file.read(CHUNK)
        row.size_bytes, row.sha256 = size, digest.hexdigest()
        db.add(row)
        await db.flush()
        await files.keep(db, who.org_id, path)
        incident.updated_at = utcnow()
        await audit.by(db, who, "evidence.uploaded", "incident", incident.id, reference=incident.reference,
                       evidence_id=row.id, filename=name, sha256=row.sha256, size_bytes=size)
        await db.commit()
    except BaseException:
        path.unlink(missing_ok=True)  # never leave a file without a database record
        raise
    await db.refresh(row, ["uploader"])
    return row, incident.reference


async def get(db: AsyncSession, evidence_id: uuid.UUID) -> tuple[Evidence, str]:
    found = (await db.execute(select(Evidence, Incident).join(Incident, Incident.id == Evidence.incident_id)
                              .where(Evidence.id == evidence_id))).one_or_none()
    if found is None:
        raise NotFound("Evidence not found")
    return found[0], found[1].reference


async def _check(db: AsyncSession, row: Evidence) -> str:
    path = _path(row)
    await files.restore(db, path)
    if not path.is_file():
        return "missing"
    return "verified" if await asyncio.to_thread(_hash_file, path) == row.sha256 else "mismatch"


async def verify(db: AsyncSession, who: Principal, evidence_id: uuid.UUID) -> tuple[Evidence, str]:
    row, reference = await get(db, evidence_id)
    row.verification_status, row.last_verified_at = await _check(db, row), utcnow()
    await audit.by(db, who, "evidence.verified", "incident", row.incident_id, reference=reference,
                   evidence_id=row.id, filename=row.original_filename, status=row.verification_status)
    await db.commit()
    return row, reference


async def open_for_download(db: AsyncSession, who: Principal, evidence_id: uuid.UUID) -> tuple[Evidence, Path]:
    row, reference = await get(db, evidence_id)
    status = await _check(db, row)
    row.verification_status, row.last_verified_at = status, utcnow()
    await audit.by(db, who, "evidence.downloaded" if status == "verified" else "evidence.download_blocked",
                   "incident", row.incident_id, reference=reference, evidence_id=row.id,
                   filename=row.original_filename, status=status)
    await db.commit()
    if status != "verified":
        raise AppError("This file failed its integrity check and cannot be downloaded",
                       code="evidence_integrity", status_code=409, details={"status": status})
    return row, _path(row)
