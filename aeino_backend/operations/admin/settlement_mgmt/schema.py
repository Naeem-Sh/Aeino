"""Pydantic schemas for admin settlement management."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SettlementItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    gift_id: int
    amount: int
    created_at: datetime


class SettlementAdminListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    host_user_id: int
    host_name: str | None = None
    host_phone: str
    # NULL for wallet-level withdrawals that span all ceremonies.
    ceremony_id: int | None = None
    ceremony_title: str | None = None
    status: str
    amount: int
    iban_snapshot: str
    created_at: datetime
    paid_at: datetime | None = None
    failed_at: datetime | None = None
    failure_reason: str | None = None
    admin_note: str | None = None
    item_count: int


class SettlementAdminSearchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[SettlementAdminListItem]
    total: int
    page: int
    page_size: int


class SettlementAdminDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    host_user_id: int
    host_name: str | None = None
    host_phone: str
    # NULL for wallet-level withdrawals that span all ceremonies.
    ceremony_id: int | None = None
    ceremony_title: str | None = None
    status: str
    amount: int
    iban_snapshot: str
    bank_account_name_snapshot: str | None = None
    processed_at: datetime | None = None
    created_at: datetime
    paid_at: datetime | None = None
    failed_at: datetime | None = None
    failure_reason: str | None = None
    admin_note: str | None = None
    item_count: int
    items: list[SettlementItemOut]


class MarkFailedIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reason: str = Field(..., min_length=5, max_length=500)


class MarkPaidIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    note: str | None = Field(None, max_length=500)
