"""Pydantic schemas for admin user management."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AdminUserOut(BaseModel):
    id: int
    email: str | None = None
    phone: str | None = None
    full_name: str | None = None
    role: str
    is_active: bool
    suspended_at: datetime | None = None
    suspended_reason: str | None = None
    last_login_at: datetime | None = None
    last_login_ip: str | None = None
    totp_enabled: bool = False
    force_password_change: bool = False
    force_totp_enroll: bool = False
    created_at: datetime
    groups: list[str] = []
    model_config = ConfigDict(from_attributes=True)


class AdminUserListOut(BaseModel):
    items: list[AdminUserOut]
    total: int
    page: int
    page_size: int

    model_config = ConfigDict(from_attributes=True)


class AdminInviteIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=200)
    phone: str | None = Field(None, min_length=10, max_length=20)
    role: str = Field(..., pattern=r"^(admin|super_admin|support)$")
    group_ids: list[int] = []


class AdminInviteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    invitation_token: str  # one-time, shown only once to inviter
    activation_url: str  # `<frontend>/activate?token=...`
    expires_in_hours: int


class AdminUserUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    full_name: str | None = Field(None, min_length=2, max_length=200)
    role: str | None = Field(None, pattern=r"^(admin|super_admin|support)$")
    is_active: bool | None = None
    suspended_reason: str | None = None
    group_ids: list[int] | None = None


class AdminResetTotpOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    requires_re_enroll: bool


class AdminResetPasswordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    invitation_token: str
    activation_url: str
