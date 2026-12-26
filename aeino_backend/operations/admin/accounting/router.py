"""Accounting router — /api/admin/accounting/*."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from operations.admin.auth.dependencies import (
    get_admin_user,
    require_admin_csrf,
    require_admin_permission,
    require_super_admin,
)
from operations.admin.shared_schemas import MessageOkOut

from .schema import (
    AccAccountCreate,
    AccAccountOut,
    AccAccountTreeNode,
    AccAccountUpdate,
    AccountLedgerOut,
    BalanceSheetOut,
    FiscalPeriodCreate,
    FiscalPeriodOut,
    IncomeStatementOut,
    JournalEntryCreate,
    JournalEntryListItem,
    JournalEntryOut,
    JournalEntryPageOut,
    TrialBalanceRow,
)
from .service import (
    svc_account_ledger,
    svc_balance_sheet,
    svc_close_fiscal_period,
    svc_confirm_entry,
    svc_create_account,
    svc_create_fiscal_period,
    svc_create_journal_entry,
    svc_delete_journal_entry,
    svc_get_accounts_tree,
    svc_get_journal_entry,
    svc_income_statement,
    svc_list_accounts,
    svc_list_fiscal_periods,
    svc_list_journal_entries,
    svc_post_entry,
    svc_reopen_fiscal_period,
    svc_reverse_entry,
    svc_trial_balance,
    svc_update_account,
    svc_update_journal_entry,
)

router = APIRouter(
    prefix="/api/admin/accounting",
    tags=["admin.accounting"],
    dependencies=[
        Depends(get_admin_user),
        Depends(require_admin_permission("acc_account", "can_view")),
    ],
)


# ────────── Chart of Accounts ──────────


@router.get("/accounts", response_model=list[AccAccountOut])
async def list_accounts(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    only_active: Annotated[bool, Query()] = False,
) -> list[AccAccountOut]:
    rows = await svc_list_accounts(db, only_active)
    return [AccAccountOut(**r) for r in rows]


@router.get("/accounts/tree", response_model=list[AccAccountTreeNode])
async def get_accounts_tree(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[AccAccountTreeNode]:
    tree = await svc_get_accounts_tree(db)
    return [AccAccountTreeNode(**n) for n in tree]


@router.post(
    "/accounts",
    response_model=AccAccountOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_account", "can_create")),
    ],
)
async def create_account(
    body: AccAccountCreate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AccAccountOut:
    out = await svc_create_account(db, body)
    return AccAccountOut(**out)


@router.patch(
    "/accounts",
    response_model=MessageOkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_account", "can_edit")),
    ],
)
async def update_account(
    body: AccAccountUpdate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_update_account(db, id, body)
    return MessageOkOut()


# ────────── Journal Entries ──────────


@router.get("/journal-entries", response_model=JournalEntryPageOut)
async def list_entries(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    status: Annotated[str | None, Query()] = None,
    journal_type: Annotated[str | None, Query()] = None,
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> JournalEntryPageOut:
    result = await svc_list_journal_entries(
        db, status, journal_type, from_date, to_date, page, page_size
    )
    return JournalEntryPageOut(
        items=[JournalEntryListItem(**i) for i in result["items"]],
        total=result["total"],
        page=result["page"],
        page_size=result["page_size"],
    )


@router.get("/journal-entries/detail", response_model=JournalEntryOut)
async def get_entry(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> JournalEntryOut:
    entry = await svc_get_journal_entry(db, id)
    return JournalEntryOut(**entry)


@router.post(
    "/journal-entries",
    response_model=JournalEntryOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_journal", "can_create")),
    ],
)
async def create_entry(
    body: JournalEntryCreate,
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> JournalEntryOut:
    entry = await svc_create_journal_entry(db, body, int(str(admin["id"])))
    return JournalEntryOut(**entry)


@router.post(
    "/journal-entries/confirm",
    response_model=MessageOkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_journal", "can_edit")),
    ],
)
async def confirm_entry(
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_confirm_entry(db, id, int(str(admin["id"])))
    return MessageOkOut()


@router.post(
    "/journal-entries/post",
    response_model=MessageOkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_journal", "can_edit")),
    ],
)
async def post_entry(
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_post_entry(db, id, int(str(admin["id"])))
    return MessageOkOut()


@router.patch(
    "/journal-entries",
    response_model=JournalEntryOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_journal", "can_edit")),
    ],
)
async def update_entry(
    body: JournalEntryCreate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> JournalEntryOut:
    entry = await svc_update_journal_entry(db, id, body)
    return JournalEntryOut(**entry)


@router.delete(
    "/journal-entries",
    response_model=MessageOkOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_journal", "can_delete")),
    ],
)
async def delete_entry(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> MessageOkOut:
    await svc_delete_journal_entry(db, id)
    return MessageOkOut()


@router.post(
    "/journal-entries/reverse",
    response_model=JournalEntryOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_journal", "can_create")),
    ],
)
async def reverse_entry(
    admin: Annotated[dict[str, object], Depends(get_admin_user)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> JournalEntryOut:
    entry = await svc_reverse_entry(db, id, int(str(admin["id"])))
    return JournalEntryOut(**entry)


# ────────── Trial Balance ──────────


@router.get("/trial-balance", response_model=list[TrialBalanceRow])
async def trial_balance(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
) -> list[TrialBalanceRow]:
    rows = await svc_trial_balance(db, from_date, to_date)
    return [TrialBalanceRow(**r) for r in rows]


# ────────── Financial Reports (ACC-4) ──────────


@router.get("/account-ledger", response_model=AccountLedgerOut)
async def account_ledger(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    account_id: Annotated[int, Query()],
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
) -> AccountLedgerOut:
    data = await svc_account_ledger(db, account_id, from_date, to_date)
    return AccountLedgerOut(**data)


@router.get("/balance-sheet", response_model=BalanceSheetOut)
async def balance_sheet(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    as_of: Annotated[date, Query()],
) -> BalanceSheetOut:
    data = await svc_balance_sheet(db, as_of)
    return BalanceSheetOut(**data)


@router.get("/income-statement", response_model=IncomeStatementOut)
async def income_statement(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
) -> IncomeStatementOut:
    data = await svc_income_statement(db, from_date, to_date)
    return IncomeStatementOut(**data)


# ────────── Fiscal Periods (ACC-5) ──────────


@router.get(
    "/fiscal-periods",
    response_model=list[FiscalPeriodOut],
    dependencies=[Depends(require_admin_permission("acc_journal", "can_view"))],
)
async def list_fiscal_periods(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[FiscalPeriodOut]:
    rows = await svc_list_fiscal_periods(db)
    return [FiscalPeriodOut(**r) for r in rows]


@router.post(
    "/fiscal-periods",
    response_model=FiscalPeriodOut,
    dependencies=[
        Depends(require_admin_csrf),
        Depends(require_admin_permission("acc_journal", "can_create")),
    ],
)
async def create_fiscal_period(
    body: FiscalPeriodCreate,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> FiscalPeriodOut:
    period = await svc_create_fiscal_period(db, body.year, body.month)
    return FiscalPeriodOut(**period)


@router.post(
    "/fiscal-periods/close",
    response_model=FiscalPeriodOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def close_fiscal_period(
    admin: Annotated[dict[str, object], Depends(require_super_admin)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> FiscalPeriodOut:
    period = await svc_close_fiscal_period(db, id, int(str(admin["id"])))
    return FiscalPeriodOut(**period)


@router.post(
    "/fiscal-periods/reopen",
    response_model=FiscalPeriodOut,
    dependencies=[Depends(require_admin_csrf)],
)
async def reopen_fiscal_period(
    _admin: Annotated[dict[str, object], Depends(require_super_admin)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    id: Annotated[int, Query(...)] = 0,
) -> FiscalPeriodOut:
    period = await svc_reopen_fiscal_period(db, id)
    return FiscalPeriodOut(**period)
