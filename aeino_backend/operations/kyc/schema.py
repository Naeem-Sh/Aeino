"""Pydantic schemas for the KYC module."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from operations.auth.utils import is_valid_iranian_national_id


class KycInitiateIn(BaseModel):
    """POST /api/kyc/initiate request body.

    national_id and birth_date are optional here — if the host already
    completed Step 1 of ceremony registration, these are already stored.
    If not provided, the existing values on the user record are used.
    At least one of the two paths must yield both fields.
    """

    model_config = ConfigDict(extra="ignore")

    national_id: str | None = Field(None, min_length=10, max_length=10)
    birth_date: date | None = None

    @field_validator("national_id")
    @classmethod
    def validate_nid(cls, v: str | None) -> str | None:
        if v is not None and not is_valid_iranian_national_id(v):
            raise ValueError("invalid national ID checksum")
        return v


class KycInitiateOut(BaseModel):
    """POST /api/kyc/initiate response."""

    model_config = ConfigDict(from_attributes=True)

    kyc_request_id: int
    kyc_status: str
    # URL for hosted-verification providers (None for mock and server-side providers).
    kyc_url: str | None
    provider: str


class KycStatusOut(BaseModel):
    """GET /api/kyc/status response."""

    kyc_status: str
    kyc_verified_at: datetime | None
    kyc_provider_ref: str | None
    # Indicates whether the user has supplied identity fields.
    has_national_id: bool
    has_birth_date: bool

    model_config = ConfigDict(from_attributes=True)


class KycWebhookIn(BaseModel):
    """POST /api/kyc/webhook — parsed from the raw JSON body."""

    provider: str
    provider_ref: str
    action: str  # 'approve' | 'reject'
    signature: str
    # Arbitrary additional fields from the provider — stored as-is.
    model_config = {"extra": "allow"}


class MockKycResolveOut(BaseModel):
    """GET /api/_mock/kyc/resolve response (dev only)."""

    model_config = ConfigDict(from_attributes=True)

    provider_ref: str
    action: str
    webhook_dispatched: bool
