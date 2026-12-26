"""Pydantic schemas for admin verification-override endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class VerificationOverrideIn(BaseModel):
    """Body required for every override call.

    The reason is mandatory: an override exists precisely because the
    automatic / host-toggle path is wrong, and the audit log must capture
    *why* a staff member chose to bypass it.
    """

    model_config = ConfigDict(extra="ignore")

    reason: str = Field(..., min_length=4, max_length=500)


class VerificationOverrideOut(BaseModel):
    target_type: str  # "user" | "ceremony" | "bank_card"
    target_id: int
    verified_at: datetime
    already_verified: bool  # True when the field had a prior timestamp — no-op happened

    model_config = ConfigDict(from_attributes=True)


class PendingBankCardItem(BaseModel):
    """One bank card awaiting central-bank owner verification by an admin."""

    bank_card_id: int
    user_id: int
    host_full_name: str | None
    host_phone: str
    card_last_4: str
    sheba_masked: str
    holder_name: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PendingBankCardListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[PendingBankCardItem]
    total: int


class UserBankCardItem(BaseModel):
    """One bank card of a specific user, with verification status, for the
    admin per-user bank-identity review action."""

    bank_card_id: int
    card_last_4: str
    sheba_masked: str
    holder_name: str
    is_default: bool
    verified_at: datetime | None
    sheba_owner_verified_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserBankCardListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    items: list[UserBankCardItem]
