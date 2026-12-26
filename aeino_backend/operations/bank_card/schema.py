"""Pydantic schemas for bank card management endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _mask_sheba(sheba: str) -> str:
    """IR21***...***0123 — shows prefix IR + 2 digits + stars + last 4."""
    if len(sheba) < 10:
        return sheba
    return sheba[:4] + "*" * (len(sheba) - 8) + sheba[-4:]


class BankCardCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    card_pan: str = Field(..., min_length=16, max_length=16)
    sheba: str = Field(..., min_length=26, max_length=26)
    holder_name: str = Field(..., min_length=2, max_length=100)

    @field_validator("card_pan", "sheba", "holder_name")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


class BankCardListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    card_last_4: str
    sheba_masked: str
    holder_name: str
    is_default: bool
    verified_at: datetime | None
    sheba_owner_verified_at: datetime | None


class BankCardListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cards: list[BankCardListItem]
