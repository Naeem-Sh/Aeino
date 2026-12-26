"""Pydantic schemas for admin host-ceremonies management."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class CeremonyGiftItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    honoree_name: str
    payer_phone: str
    amount: int
    commission_amount: int
    total_paid: int
    status: str
    is_proxy_gift: bool
    paid_at: datetime | None = None
    created_at: datetime


class AdminCeremonyListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    slug: str | None = None
    short_code: str | None = None
    ceremony_type_name_fa: str
    event_date: date
    location_display: str | None = None
    host_name: str | None = None
    host_phone: str
    status: str
    paid_gift_count: int
    total_paid_gift_amount: int
    # Drives the alarm marker on the row. `open_report_count` is the badge;
    # `report_count` keeps a ceremony that was already dealt with legible
    # instead of looking untouched once its reports are closed.
    open_report_count: int = 0
    report_count: int = 0
    active_suspension_count: int = 0
    created_at: datetime


class AdminCeremonyListOut(BaseModel):
    items: list[AdminCeremonyListItem]
    total: int
    # Global tally across every ceremony — the sidebar badge.
    open_report_count: int = 0


class CeremonyPreviewSample(BaseModel):
    """One ceremony the Content Studio can frame while editing public copy.

    Deliberately narrow: a short code to build the URL with, and just enough
    identity for the operator to tell one sample from another. No host, no
    money — picking a preview target is not a reason to read either.
    """

    model_config = ConfigDict(from_attributes=True)

    short_code: str
    display_name: str
    ceremony_type_code: str
    ceremony_type_name_fa: str
    status: str
    event_date: date


class CeremonyPreviewSampleListOut(BaseModel):
    items: list[CeremonyPreviewSample]


class AdminCeremonyDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    slug: str | None = None
    short_code: str | None = None
    ceremony_type_name_fa: str
    event_date: date
    location_display: str | None = None
    host_name: str | None = None
    host_phone: str
    status: str
    beneficiary_primary_name: str | None = None
    beneficiary_secondary_name: str | None = None
    paid_gift_count: int
    total_paid_gift_amount: int
    open_report_count: int = 0
    report_count: int = 0
    active_suspension_count: int = 0
    created_at: datetime
    published_at: datetime | None = None
    gifts: list[CeremonyGiftItem]
