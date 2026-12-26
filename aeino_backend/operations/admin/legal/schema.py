"""Schemas for admin legal — judicial report."""

from pydantic import BaseModel, ConfigDict


class JudicialGiftItem(BaseModel):
    gift_id: int
    amount: int
    commission_amount: int
    total_paid: int
    status: str
    honoree_name: str | None
    honoree_phone: str | None
    paid_at: str | None
    refunded_at: str | None
    created_at: str
    # Host-recorded cash gift: listed for completeness, never in the money totals.
    is_cash_gift: bool = False


class JudicialSettlementItem(BaseModel):
    settlement_id: int
    amount: int
    status: str
    iban_snapshot: str
    bank_account_name_snapshot: str | None
    created_at: str
    processed_at: str | None


class JudicialCeremonyItem(BaseModel):
    ceremony_id: int
    display_name: str
    event_date: str
    status: str
    slug: str | None
    beneficiary_primary_name: str | None
    beneficiary_primary_national_id: str | None
    beneficiary_secondary_name: str | None
    published_at: str | None
    created_at: str
    total_gifts: int
    total_paid_amount: int
    total_commission: int
    settlements: list[JudicialSettlementItem]
    gifts: list[JudicialGiftItem]


class JudicialReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    generated_at: str
    report_type: str  # "user" | "ceremony"
    user_id: int
    phone: str
    full_name: str | None
    national_id: str | None
    birth_date: str | None
    kyc_status: str
    iban: str | None
    bank_account_name: str | None
    account_created_at: str
    ceremonies: list[JudicialCeremonyItem]
    summary_total_ceremonies: int
    summary_total_gifts_paid: int
    summary_total_gift_amount: int
    summary_total_commission: int
    summary_total_settled: int
