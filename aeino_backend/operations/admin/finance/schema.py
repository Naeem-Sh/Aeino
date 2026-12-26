"""Pydantic schemas for admin finance endpoints."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class RevenueSummaryOut(BaseModel):
    model_config = ConfigDict(extra="ignore", from_attributes=True)

    from_date: str
    to_date: str
    setup_fee_total: int
    gift_commission_total: int
    #: Verified `purpose='invitation'` transactions — the third fee (ADR 0035).
    invitation_fee_total: int
    period_gift_count: int
    period_ceremony_count: int


class ReconciliationDiscrepancyItem(BaseModel):
    gift_id: int
    gift_amount_rial: int
    gift_status: str
    txn_id: int | None
    txn_amount: int | None
    txn_status: str | None
    discrepancy_type: str  # "missing_txn" | "amount_mismatch" | "unmatched_txn"


class ReconciliationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_date: str
    to_date: str
    # Gift-payment reconciliation
    paid_gifts_count: int
    paid_gifts_db_total: int
    verified_gift_txns_count: int
    verified_gift_txns_total: int
    gift_discrepancy: int
    # Setup-fee reconciliation
    setup_fee_db_count: int
    setup_fee_db_total: int
    setup_fee_txns_count: int
    setup_fee_txns_total: int
    setup_fee_discrepancy: int
    # Suspicious items (gift paid but txn not verified, or amount mismatch)
    suspicious_items: list[ReconciliationDiscrepancyItem]
    # Gifts↔payment_transactions mutual-reference check (both sides are loose,
    # no FK — ADR 0008/0016 §3): count of verified gift txns in the window
    # whose primary gift_id does not point back at this same transaction.
    mutual_ref_mismatch_count: int


class RevenueBreakdownItem(BaseModel):
    """One payment behind a revenue tile — which ceremony, and when."""

    model_config = ConfigDict(from_attributes=True)

    #: PaymentTransaction.id for the two host-paid fees, Gift.id for commissions.
    id: int
    ceremony_id: int | None
    ceremony_title: str | None
    ceremony_short_code: str | None
    host_name: str | None
    #: Who the money came from — the host for a fee, the payer for a gift.
    payer_name: str | None
    amount: int
    #: The timestamp the period filter counted this row on, so a drill-down can
    #: never show a row dated outside the range its own total was computed from.
    occurred_at: datetime


class RevenueBreakdownOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str
    from_date: str
    to_date: str
    items: list[RevenueBreakdownItem]
    total: int
    #: Sum over the whole period, not just this page — the figure on the tile.
    total_amount: int
    page: int
    page_size: int


class CeremonyRevenueItem(BaseModel):
    """One ceremony's contribution to Aeino's revenue over the selected period.

    Every money field is in Rials and counts only what the period's tiles count,
    so the column sums reconcile with «کارمزد ثبت مراسم», «کارمزد هدایا» and
    «کارمزد دعوت‌نامه» above the table.
    """

    model_config = ConfigDict(from_attributes=True)

    ceremony_id: int
    ceremony_title: str | None
    ceremony_short_code: str | None
    ceremony_type_name_fa: str | None
    host_name: str | None
    host_phone: str | None
    event_date: date | None
    status: str

    # ── volume ──────────────────────────────────────────────────────────────
    paid_gift_count: int
    gift_amount_total: int
    #: Mean paid gift, floor-divided. 0 when the ceremony took no gift in period.
    avg_gift_amount: int

    # ── revenue ─────────────────────────────────────────────────────────────
    setup_fee_amount: int
    gift_commission_amount: int
    #: Verified invitation-order payments for this ceremony in the period. A
    #: ceremony can buy several send runs, so this is a sum, not one order.
    invitation_fee_amount: int
    #: How many of those orders — the count behind `invitation_fee_amount`, the
    #: same way `paid_gift_count` sits behind the commission.
    invitation_order_count: int
    total_revenue: int
    #: gift_commission / gift_amount × 100. Null when no gift was paid — a rate
    #: over an empty base is undefined, and printing 0٪ would read as "free".
    effective_commission_rate: float | None
    #: This ceremony's share of the period's whole revenue, in percent.
    revenue_share_pct: float

    # ── leakage ─────────────────────────────────────────────────────────────
    #: Gifts refunded in the period. Their commission is excluded from
    #: `gift_commission_amount` (the tiles count `paid` only), so this column is
    #: revenue that was booked and then reversed.
    refunded_gift_count: int
    refunded_commission_amount: int

    #: Latest revenue-bearing event in the period — the timestamp the period
    #: filter matched on, for the same reason `RevenueBreakdownItem` uses it.
    last_revenue_at: datetime | None


class CeremonyRevenueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_date: str
    to_date: str
    items: list[CeremonyRevenueItem]
    #: Ceremonies with revenue in the period, before any truncation.
    total: int
    #: Period grand totals, computed exactly as the dashboard tiles are.
    setup_fee_total: int
    gift_commission_total: int
    invitation_fee_total: int
    total_revenue: int
    #: Revenue the period earned that no ceremony row accounts for — a fee
    #: transaction with no `ceremony_id`. Normally 0; when it is not, the table
    #: cannot sum to the tiles and the UI has to say so rather than let an admin
    #: hunt for the missing rials.
    unattributed_revenue: int
    #: True when more ceremonies had revenue than `admin_finance_ceremony_rows_max`.
    #: The rows returned are the highest-revenue ones.
    truncated: bool
