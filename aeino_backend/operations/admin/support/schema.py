"""Schemas for admin support — user journey."""

from pydantic import BaseModel, ConfigDict


class JourneyEvent(BaseModel):
    event_type: str
    timestamp: str
    label: str
    amount: int | None = None
    ceremony_id: int | None = None
    ceremony_title: str | None = None
    extra: dict[str, object] = {}


class UserJourneyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    phone: str
    full_name: str | None
    national_id: str | None
    kyc_status: str
    is_active: bool
    suspended_at: str | None
    created_at: str
    events: list[JourneyEvent]
    total_ceremonies: int
    total_gifts_received: int
    total_gifts_received_amount: int
    total_settlements_paid: int
    total_settlements_paid_amount: int
