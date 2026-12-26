"""Pydantic schemas for the auth module."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RequestOtpIn(BaseModel):
    """POST /auth/request-otp request body."""

    model_config = ConfigDict(extra="ignore")

    phone: str  # E.164 format, validated by service layer


class RequestOtpOut(BaseModel):
    """POST /auth/request-otp response."""

    message: str
    expires_in: int  # seconds until OTP expires


class VerifyOtpIn(BaseModel):
    """POST /auth/verify-otp request body."""

    model_config = ConfigDict(extra="ignore")

    phone: str
    code: str


class VerifyOtpOut(BaseModel):
    """POST /auth/verify-otp response (before /me is fetched)."""

    full_name: str | None
    # csrf is included so mobile clients that cannot read Set-Cookie headers
    # (some iOS/Android runtimes filter them) can still obtain the CSRF token.
    # Web clients ignore this field — they read the aeino_pub_csrf cookie directly.
    csrf: str | None = None


class MeOut(BaseModel):
    """GET /auth/me response — also used as CurrentUser in auth context."""

    id: int
    phone: str
    full_name: str | None
    # Every row in `users` is a host now (staff moved to admin_users, ADR 0039).
    # Kept as a constant field so the host/mobile API contract is unchanged.
    role: str = "host"
    kyc_status: str
    # Frontend gates the dashboard nav on this — null = identity not verified,
    # only Profile is reachable. Populated by the profile-driven identity flow
    # (or by the wizard step-1 fallback).
    host_identity_verified_at: datetime | None = None


class MobileVerifyOtpOut(
    BaseModel
):  # sl1: ignore — RFC 6749 bearer token is the correct response for mobile auth
    """POST /auth/mobile/verify-otp response — RFC 6749-style bearer token."""

    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int  # seconds until the token expires
    full_name: str | None


class StepUpOtpRequestOut(BaseModel):
    """POST /auth/step-up/request-otp response."""

    expires_in: int  # seconds until the step-up OTP expires


class StepUpOtpVerifyIn(BaseModel):
    """POST /auth/step-up/verify-otp request body."""

    model_config = ConfigDict(extra="ignore")

    code: str = Field(..., min_length=6, max_length=6)

    @field_validator("code")
    @classmethod
    def strip_code(cls, v: str) -> str:
        return v.strip()


class StepUpOtpVerifyOut(BaseModel):
    """POST /auth/step-up/verify-otp response."""

    verified: bool
    expires_in: int  # seconds the verified flag stays valid (single-use regardless)


class UpdateMeIn(BaseModel):
    """PATCH /auth/me request body."""

    model_config = ConfigDict(extra="ignore")

    full_name: str = Field(..., min_length=3, max_length=100)

    @field_validator("full_name")
    @classmethod
    def strip_whitespace(cls, v: str) -> str:
        return v.strip()
