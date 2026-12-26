"""Pydantic schemas for the settlement module."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SettlementBalanceOut(BaseModel):
    """Available balance summary for a ceremony — returned by GET /balance."""

    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    total_paid_amount: int  # SUM(gift.amount) for all paid gifts
    already_settled_amount: int  # SUM of items in non-failed settlements
    available_amount: int  # total_paid - already_settled (never negative)
    pending_settlement_id: int | None  # id if a requested|processing settlement exists


class SettlementListItem(BaseModel):
    id: int
    ceremony_id: int
    status: str
    amount: int
    iban_snapshot: str
    bank_account_name_snapshot: str | None
    created_at: datetime
    paid_at: datetime | None
    failed_at: datetime | None
    failure_reason: str | None

    model_config = ConfigDict(from_attributes=True)


class SettlementListPageOut(BaseModel):
    items: list[SettlementListItem]
    total: int
    page: int
    page_size: int

    model_config = ConfigDict(from_attributes=True)


class SettlementDetailOut(SettlementListItem):
    """Extended view — includes admin-only fields and item count."""

    host_user_id: int
    processed_at: datetime | None
    admin_note: str | None
    item_count: int
