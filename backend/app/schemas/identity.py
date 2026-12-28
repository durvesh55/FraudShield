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


def _timezone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError("Unknown IANA timezone")
    return value


class LoginIn(ApiInput):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class MfaLoginIn(ApiInput):
    challenge: str = Field(min_length=20, max_length=100)
    code: str = Field(min_length=6, max_length=40)


class ForgotPasswordIn(ApiInput):
    email: EmailStr


class NewPasswordIn(ApiInput):
    """Used by both emailed links: the token from the link and the password the person chose."""

    token: str = Field(min_length=20, max_length=100)
    password: str = Field(max_length=200)

    _check = field_validator("password")(_strong)


class RegisterIn(ApiInput):
    organization_name: str = Field(min_length=2, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    timezone: str = "Asia/Kolkata"

    _tz = field_validator("timezone")(lambda value: _timezone(value))


class PasswordIn(ApiInput):
    password: str = Field(min_length=1, max_length=200)


class MfaCodeIn(ApiInput):
    code: str = Field(min_length=6, max_length=40)


class MfaChangeIn(PasswordIn, MfaCodeIn):
    pass


class MfaSetupOut(ApiModel):
    secret: str
    uri: str


class RecoveryCodesOut(ApiModel):
    recovery_codes: list[str]


class AuthOptionsOut(ApiModel):
    password_reset: bool
    registration: bool
    mail_to_folder: bool  # development only: messages are saved on the server, not sent
    demo: bool  # visitors may look around without a password


class AccountsImportIn(ApiInput):
    csv: str = Field(min_length=1, max_length=1_500_000)


class AccountsImportOut(ApiModel):
    added: int
    already_present: int


class ApiKeyIn(ApiInput):
    name: str = Field(min_length=2, max_length=80)
    expires_in_days: int | None = Field(ge=1, le=730)


class ApiKeyOut(ApiModel):
    id: uuid.UUID
    name: str
    last4: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    last_used_ip: str | None


class ApiKeyCreatedOut(ApiKeyOut):
    key: str  # shown once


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
    require_mfa: bool = False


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
    require_mfa: bool | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str | None) -> str | None:
        return None if value is None else _timezone(value)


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
    mfa_enabled: bool = False
    recovery_codes_left: int = 0
    is_demo_visitor: bool = False  # a shared sign-in, so the account itself cannot be changed


class TokenOut(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: MeOut


class MfaChallengeOut(ApiModel):
    """The password was right; a code is needed before a session is issued."""

    mfa_required: Literal[True] = True
    challenge: str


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
    mfa_enabled: bool
    last_login_at: datetime | None
    joined_at: datetime


class MemberCreate(ApiInput):
    """For operator commands only. In the web app people join through an emailed invitation."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: RoleCode
    password: str = Field(max_length=200)

    _check = field_validator("password")(_strong)


class InvitationIn(ApiInput):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: RoleCode


class InvitationCancelIn(ApiInput):
    email: EmailStr


class InvitationOut(ApiModel):
    email: str
    full_name: str
    role: str
    expires_at: datetime


class InvitationTokenIn(ApiInput):
    token: str = Field(min_length=20, max_length=100)


class InvitationInfoOut(ApiModel):
    organization_name: str
    role_name: str
    email: str


class MemberPatch(ApiInput):
    role: RoleCode | None = None
    is_active: bool | None = None


class RoleOut(ApiModel):
    code: str
    name: str
    description: str
    permissions: list[str]
