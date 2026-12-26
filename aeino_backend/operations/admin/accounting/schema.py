"""Pydantic schemas for the accounting module."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ─────────────── Chart of Accounts ───────────────


class AccAccountOut(BaseModel):
    id: int
    code: str
    title_fa: str
    title_en: str | None = None
    nature: str
    category: str
    parent_id: int | None = None
    level: int
    is_active: bool
    is_detail: bool
    description: str | None = None
    model_config = ConfigDict(from_attributes=True)


class AccAccountCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(..., min_length=1, max_length=50)
    title_fa: str = Field(..., min_length=1, max_length=200)
    title_en: str | None = Field(None, max_length=200)
    nature: str = Field(..., pattern=r"^(debtor|creditor|both)$")
    category: str = Field(..., pattern=r"^(asset|liability|equity|revenue|expense)$")
    parent_id: int | None = None
    is_detail: bool = False
    description: str | None = None


class AccAccountUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title_fa: str | None = Field(None, min_length=1, max_length=200)
    title_en: str | None = Field(None, max_length=200)
    nature: str | None = Field(None, pattern=r"^(debtor|creditor|both)$")
    is_active: bool | None = None
    is_detail: bool | None = None
    description: str | None = None


class AccAccountTreeNode(AccAccountOut):
    children: list["AccAccountTreeNode"] = Field(default_factory=list)


# ─────────────── Journal Entry ───────────────


class JournalLineIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    account_id: int
    description: str | None = Field(None, max_length=300)
    debit: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    credit: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))

    @model_validator(mode="after")
    def _check_exclusive(self) -> "JournalLineIn":
        if self.debit > 0 and self.credit > 0:
            raise ValueError("a line cannot have both debit and credit")
        if self.debit == 0 and self.credit == 0:
            raise ValueError("a line must have a non-zero debit or credit")
        return self


class JournalLineOut(BaseModel):
    id: int
    journal_entry_id: int
    account_id: int
    line_number: int
    description: str | None = None
    debit: Decimal
    credit: Decimal
    account_code: str | None = None
    account_title_fa: str | None = None
    model_config = ConfigDict(from_attributes=True)


class JournalEntryCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    entry_date: date
    description: str = Field(..., min_length=1, max_length=500)
    journal_type: str = Field(
        default="general",
        pattern=(
            r"^(general|gift|ceremony_setup|invitation|refund"
            r"|settlement|adjustment|opening|closing)$"
        ),
    )
    lines: list[JournalLineIn] = Field(..., min_length=2, max_length=200)

    @model_validator(mode="after")
    def _check_balanced(self) -> "JournalEntryCreate":
        tot_d = sum((line.debit for line in self.lines), Decimal("0"))
        tot_c = sum((line.credit for line in self.lines), Decimal("0"))
        if tot_d != tot_c:
            raise ValueError(f"debit total {tot_d} != credit total {tot_c}")
        return self


class JournalEntryOut(BaseModel):
    id: int
    entry_number: int
    entry_date: date
    description: str
    journal_type: str
    status: str
    total_debit: Decimal
    total_credit: Decimal
    is_auto_generated: bool
    created_by_user_id: int
    confirmed_at: datetime | None = None
    posted_at: datetime | None = None
    created_at: datetime
    lines: list[JournalLineOut] = Field(default_factory=list)
    model_config = ConfigDict(from_attributes=True)


class JournalEntryListItem(BaseModel):
    id: int
    entry_number: int
    entry_date: date
    description: str
    journal_type: str
    status: str
    total_debit: Decimal
    total_credit: Decimal
    lines_count: int
    model_config = ConfigDict(from_attributes=True)


class JournalEntryPageOut(BaseModel):
    items: list[JournalEntryListItem]
    total: int
    page: int
    page_size: int


class TrialBalanceRow(BaseModel):
    account_id: int
    account_code: str
    account_title_fa: str
    category: str
    debit_sum: Decimal
    credit_sum: Decimal
    balance: Decimal  # debit_sum - credit_sum (signed by nature)


# ────────── Account Ledger (دفتر معین) ──────────


class AccountLedgerRow(BaseModel):
    entry_id: int
    entry_number: int
    entry_date: date
    description: str  # line description if present, else the entry description
    debit: Decimal
    credit: Decimal
    balance: Decimal  # running balance: opening + Σ(debit − credit) up to this row


class AccountLedgerOut(BaseModel):
    account_id: int
    account_code: str
    account_title_fa: str
    category: str
    nature: str
    from_date: date | None
    to_date: date | None
    opening_balance: Decimal  # Σ(debit − credit) of posted lines before from_date
    rows: list[AccountLedgerRow]
    total_debit: Decimal
    total_credit: Decimal
    closing_balance: Decimal  # opening_balance + total_debit − total_credit


# ────────── Balance Sheet (ترازنامه) ──────────


class BalanceSheetLine(BaseModel):
    account_id: int
    account_code: str
    account_title_fa: str
    amount: Decimal  # positive natural sign (assets: debit−credit; liab/equity: credit−debit)


class BalanceSheetOut(BaseModel):
    as_of: date
    assets: list[BalanceSheetLine]
    total_assets: Decimal
    liabilities: list[BalanceSheetLine]
    total_liabilities: Decimal
    equity: list[BalanceSheetLine]
    total_equity_base: Decimal  # equity accounts only, before current-period result
    net_income: Decimal  # revenue − expense to date, folded into equity so the sheet balances
    total_equity: Decimal  # total_equity_base + net_income
    total_liabilities_and_equity: Decimal  # total_liabilities + total_equity
    is_balanced: bool  # total_assets == total_liabilities_and_equity


# ────────── Income Statement (صورت سود و زیان) ──────────


class IncomeStatementLine(BaseModel):
    account_id: int
    account_code: str
    account_title_fa: str
    amount: Decimal  # positive in natural sign (revenue: credit−debit; expense: debit−credit)


class IncomeStatementOut(BaseModel):
    from_date: date | None
    to_date: date | None
    revenues: list[IncomeStatementLine]
    total_revenue: Decimal
    expenses: list[IncomeStatementLine]
    total_expense: Decimal
    net_income: Decimal  # total_revenue − total_expense


# ────────── Fiscal Periods (ACC-5 / G-36) ──────────


class FiscalPeriodCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Gregorian year — matches ``entry_date``/``year_part`` on journal entries.
    year: int = Field(..., ge=2000, le=2100)
    month: int = Field(default=0, ge=0, le=12)  # 0 = annual period, 1-12 = monthly


class FiscalPeriodOut(BaseModel):
    id: int
    year: int
    month: int  # 0 = annual period, 1-12 = monthly
    status: str  # "open" | "closed"
    closed_at: datetime | None = None
    closed_by_user_id: int | None = None
    closing_entry_id: int | None = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


AccAccountTreeNode.model_rebuild()
