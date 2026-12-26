"""Pydantic schemas for admin auth."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class AdminLoginStep1In(BaseModel):
    """Step 1: email + password → returns a pre-auth token requiring TOTP."""

    model_config = ConfigDict(extra="ignore")

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class AdminLoginStep1Out(BaseModel):
    """Step 1 response — proceed to TOTP if status == 'totp_required'."""

    model_config = ConfigDict(from_attributes=True)

    status: str  # "totp_required" | "totp_enroll_required"
    pre_auth_token: str  # short-lived (5 min) Redis-stored token
    requires_password_change: bool
    requires_totp_enroll: bool


class AdminLoginStep2In(BaseModel):
    """Step 2: pre-auth token + 6-digit TOTP code → final session."""

    model_config = ConfigDict(extra="ignore")

    pre_auth_token: str
    code: str = Field(..., min_length=6, max_length=10)

    @field_validator("code")
    @classmethod
    def normalize(cls, v: str) -> str:
        return v.strip().replace("-", "").replace(" ", "")


class AdminLoginStep2Out(BaseModel):
    """Step 2 response — admin profile (session set via cookie)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str | None
    role: str


class AdminMeOut(BaseModel):
    """GET /admin/auth/me response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str | None
    role: str
    permissions: dict[str, dict[str, bool]]  # {entity_key: {can_view, can_create, ...}}
    is_super_admin: bool
    force_password_change: bool


class AdminChangePasswordIn(BaseModel):
    """POST /admin/auth/change-password."""

    model_config = ConfigDict(extra="ignore")

    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=10, max_length=128)


class AdminTotpEnrollStartOut(BaseModel):
    """POST /admin/auth/totp/enroll — generates secret + QR URI."""

    model_config = ConfigDict(from_attributes=True)

    secret: str  # base32 — show ONLY at enrollment
    provisioning_uri: str  # otpauth:// for QR code
    recovery_codes: list[str]  # one-time fallback codes


class AdminTotpEnrollConfirmIn(BaseModel):
    """POST /admin/auth/totp/confirm — verify first code → enable TOTP."""

    model_config = ConfigDict(extra="ignore")

    code: str = Field(..., min_length=6, max_length=10)

    @field_validator("code")
    @classmethod
    def normalize(cls, v: str) -> str:
        return v.strip().replace("-", "").replace(" ", "")


class AdminLoginTotpEnrollStartIn(BaseModel):
    """POST /admin/auth/login/totp-enroll/start — pre-auth-token-scoped enroll,
    used on first login before a full session exists."""

    model_config = ConfigDict(extra="ignore")

    pre_auth_token: str


class AdminLoginTotpEnrollFinishIn(BaseModel):
    """POST /admin/auth/login/totp-enroll/finish — verify the first code and,
    on success, log the admin in."""

    model_config = ConfigDict(extra="ignore")

    pre_auth_token: str
    code: str = Field(..., min_length=6, max_length=10)

    @field_validator("code")
    @classmethod
    def normalize(cls, v: str) -> str:
        return v.strip().replace("-", "").replace(" ", "")


class AdminActivateIn(BaseModel):
    """POST /admin/auth/activate — first-time activation via invitation token."""

    model_config = ConfigDict(extra="ignore")

    token: str = Field(..., min_length=20, max_length=120)
    new_password: str = Field(..., min_length=10, max_length=128)
