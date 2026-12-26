"""Pydantic schemas for admin host-user management."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class HostUserCeremonyItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    status: str
    event_date: date
    created_at: datetime


class HostUserListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone: str
    full_name: str | None = None
    # Constant — host-user management only ever lists hosts (ADR 0039).
    role: str = "host"
    kyc_status: str
    bank_verified: bool = False
    is_active: bool
    suspended_at: datetime | None = None
    ceremony_count: int
    created_at: datetime


class HostUserSearchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[HostUserListItem]
    total: int
    page: int
    page_size: int


class HostUserDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone: str
    full_name: str | None = None
    # Constant — host-user management only ever lists hosts (ADR 0039).
    role: str = "host"
    kyc_status: str
    bank_verified: bool = False
    is_active: bool
    suspended_at: datetime | None = None
    suspended_reason: str | None = None
    national_id: str | None = None
    birth_date: date | None = None
    iban: str | None = None
    bank_account_name: str | None = None
    created_at: datetime
    ceremony_count: int
    gift_count_as_payer: int
    gift_total_paid_rial: int
    recent_ceremonies: list[HostUserCeremonyItem]


class HostUserSuspendIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reason: str = Field(..., min_length=5, max_length=500)
