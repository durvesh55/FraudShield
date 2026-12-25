from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore", protected_namespaces=())


class ApiInput(BaseModel):
    """Request bodies reject unknown fields, so e.g. an `organization_id` is never silently accepted."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, protected_namespaces=())


class PageOut[T](ApiModel):
    items: list[T]
    total: int
    page: int
    page_size: int


class UserRef(ApiModel):
    id: uuid.UUID
    full_name: str
    email: str


class Message(ApiModel):
    message: str


class Timestamps(ApiModel):
    created_at: datetime
