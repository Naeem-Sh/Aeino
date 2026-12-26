"""Pydantic schemas for the wallet module."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict


class WalletBalanceOut(BaseModel):
    model_config = ConfigDict(extra="ignore", from_attributes=True)

    balance_rial: int
    total_received_rial: int
    total_withdrawn_rial: int
    pending_withdrawal_rial: int = 0


class WalletTransactionItem(BaseModel):
    """One row in the unified transaction ledger.

    type='collection'  — aggregate of paid gifts for one ceremony
    type='withdrawal'  — one settlement withdrawal request
    """

    model_config = ConfigDict(extra="ignore")

    type: Literal["collection", "withdrawal"]

    # collection-specific (None for withdrawals)
    ceremony_id: int | None = None
    ceremony_title: str | None = None
    ceremony_slug: str | None = None

    # withdrawal-specific (None for collections)
    settlement_id: int | None = None
    settlement_status: str | None = None
    # Admin-entered reason, only present on failed withdrawals.
    failure_reason: str | None = None

    # common
    amount_rial: int
    transaction_date: date | None = None


class WalletTransactionsOut(BaseModel):
    model_config = ConfigDict(extra="ignore", from_attributes=True)

    items: list[WalletTransactionItem]
    total: int
    page: int
    page_size: int


class WalletWithdrawOut(BaseModel):
    """Response after a successful wallet withdrawal request."""

    model_config = ConfigDict(extra="ignore", from_attributes=True)

    settlement_id: int
    amount_rial: int
    bank_card_last_4: str
    sheba_masked: str
    status: str
