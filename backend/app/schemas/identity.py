from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal
from zoneinfo import available_timezones

from pydantic import EmailStr, Field, field_validator

from app.core.security import validate_password_strength
from app.schemas.common import ApiInput, ApiModel

RoleCode = Literal["org_admin", "security_manager", "soc_analyst", "auditor", "viewer"]


def _strong(value: str) -> str:
    validate_password_strength(value)
    return value


class LoginIn(ApiInput):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class SwitchOrgIn(ApiInput):
    organization_id: uuid.UUID


class ChangePasswordIn(ApiInput):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(max_length=200)

    _check = field_validator("new_password")(_strong)


class ProfileIn(ApiInput):
    full_name: str = Field(min_length=2, max_length=200)


class OrgSettings(ApiModel):
    alert_threshold: int = Field(default=60, ge=1, le=100)
    audit_reads: bool = False


class OrganizationOut(ApiModel):
    id: uuid.UUID
    name: str
    slug: str
    country: str
    timezone: str
    default_currency: str
    is_demo: bool
    settings: OrgSettings


class OrganizationPatch(ApiInput):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    timezone: str | None = None
    alert_threshold: int | None = Field(default=None, ge=1, le=100)
    audit_reads: bool | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str | None) -> str | None:
        if value is not None and value not in available_timezones():
            raise ValueError("Unknown IANA timezone")
        return value


class MembershipOut(ApiModel):
    organization_id: uuid.UUID
    organization_name: str
    role: str
    role_name: str


class MeOut(ApiModel):
    id: uuid.UUID
    email: str
    full_name: str
    last_login_at: datetime | None
    role: str
    role_name: str
    permissions: list[str]
    organization: OrganizationOut
    memberships: list[MembershipOut]


class TokenOut(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: MeOut


class SessionOut(ApiModel):
    id: uuid.UUID
    ip_address: str | None
    user_agent: str | None
    signed_in_at: datetime
    last_active_at: datetime
    current: bool


class MemberOut(ApiModel):
    id: uuid.UUID  # user id
    email: str
    full_name: str
    role: str
    role_name: str
    is_active: bool
    last_login_at: datetime | None
    joined_at: datetime


class MemberCreate(ApiInput):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: RoleCode
    password: str = Field(max_length=200)

    _check = field_validator("password")(_strong)


class MemberPatch(ApiInput):
    role: RoleCode | None = None
    is_active: bool | None = None


class RoleOut(ApiModel):
    code: str
    name: str
    description: str
    permissions: list[str]
