"""Pydantic schemas for the user profile module."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class UserProfileOut(BaseModel):
    id: int
    phone: str
    full_name: str | None
    # Constant — every `users` row is a host (staff moved to admin_users, ADR 0039).
    role: str = "host"
    kyc_status: str
    iban: str | None
    bank_account_name: str | None
    # Host identity (ADR 0020 + 2026-05-24 profile-driven verification flow).
    # Frontend uses ``host_identity_verified_at`` to gate the dashboard nav and
    # decide whether to skip wizard step 1.
    national_id: str | None
    birth_date: date | None
    host_identity_verified_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class IdentityInquireIn(BaseModel):
    """Profile-driven identity verification — step 1: submit national_id + birth_date.

    Triggers a simulated «استعلام از سایت ثبت احوال». A 6-digit code is generated
    and returned in the response (since we're not actually hitting an external
    registry in MVP); the same code is stored in Redis with a short TTL keyed by
    user_id. The frontend echoes the code to the user as part of the simulation
    and then calls /verify with the typed code to complete verification.
    """

    model_config = ConfigDict(extra="ignore")

    national_id: str = Field(..., min_length=10, max_length=10)
    birth_date: date

    @field_validator("national_id")
    @classmethod
    def strip_nid(cls, v: str) -> str:
        return v.strip()


class IdentityInquireOut(BaseModel):
    """Response carries the simulated OTP — MVP-only, replaced by SMS when the
    NIO/ثبت احوال adapter lands."""

    model_config = ConfigDict(from_attributes=True)

    simulated_code: str
    ttl_seconds: int


class IdentityVerifyIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(..., min_length=6, max_length=6)

    @field_validator("code")
    @classmethod
    def strip_code(cls, v: str) -> str:
        return v.strip()


class IdentityVerifyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    host_identity_verified_at: datetime


class UserProfileUpdate(BaseModel):
    """Extended profile fields editable via PATCH /api/user."""

    model_config = ConfigDict(extra="ignore")

    full_name: str | None = Field(None, max_length=100)
    iban: str | None = Field(None, max_length=26)
    bank_account_name: str | None = Field(None, max_length=100)
    expo_push_token: str | None = Field(None, max_length=200)

    @field_validator("iban")
    @classmethod
    def normalize_iban(cls, v: str | None) -> str | None:
        if v is not None:
            return v.replace(" ", "").upper()
        return v

    @model_validator(mode="after")
    def validate_bank_info(self) -> "UserProfileUpdate":
        if self.iban and not self.bank_account_name:
            raise ValueError("bank_account_name is required when iban is set")
        return self
