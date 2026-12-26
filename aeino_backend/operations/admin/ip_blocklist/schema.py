"""Pydantic schemas for IP blocklist endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class IpBlocklistIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ip: str = Field(..., min_length=7, max_length=45, description="IPv4 or IPv6 address")
    reason: str = Field(..., min_length=4, max_length=500)
    expires_at: datetime | None = None


class IpBlocklistOut(BaseModel):
    model_config = ConfigDict(extra="ignore", from_attributes=True)

    ip: str
    reason: str
    blocked_at: datetime
    blocked_by_user_id: int | None
    expires_at: datetime | None


class IpBlocklistListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[IpBlocklistOut]
    total: int
    page: int
    page_size: int
