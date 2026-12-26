"""Pydantic schemas for admin refund management."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RefundInitiateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reason: str = Field(..., min_length=5, max_length=1000)


class RefundApproveIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    note: str | None = Field(None, max_length=500)


class RefundRejectIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    note: str = Field(..., min_length=5, max_length=500)


class RefundRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    gift_id: int
    amount_snapshot: int
    status: str
    reason: str
    requested_by_admin_id: int
    approved_by_admin_id: int | None
    approved_at: datetime | None
    rejected_at: datetime | None
    admin_note: str | None
    created_at: datetime


class RefundListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    gift_id: int
    amount_snapshot: int
    status: str
    reason: str
    requested_by_admin_id: int
    created_at: datetime
    approved_at: datetime | None
    rejected_at: datetime | None


class RefundSearchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[RefundListItem]
    total: int
    page: int
    page_size: int
