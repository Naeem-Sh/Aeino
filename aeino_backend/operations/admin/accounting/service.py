"""Service layer for the accounting module."""

import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, cast

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from errors import ErrorCode, app_error

from .crud import (
    crud_account_ledger_lines,
    crud_account_opening_balance,
    crud_change_entry_status,
    crud_create_account,
    crud_create_fiscal_period,
    crud_create_journal_entry,
    crud_delete_journal_entry,
    crud_find_auto_entry_by_source,
    crud_find_entry_by_source,
    crud_get_account,
    crud_get_account_by_code,
    crud_get_account_meta,
    crud_get_fiscal_period,
    crud_get_journal_entry,
    crud_is_date_in_closed_period,
    crud_list_accounts,
    crud_list_fiscal_periods,
    crud_list_journal_entries,
    crud_set_period_status,
    crud_trial_balance,
    crud_update_account,
    crud_update_journal_entry,
)
from .models import PERIOD_MONTH_ANNUAL, PERIOD_STATUS_CLOSED, PERIOD_STATUS_OPEN

if TYPE_CHECKING:
    from .schema import AccAccountCreate, AccAccountUpdate, JournalEntryCreate

logger = logging.getLogger(__name__)


# ────────── Chart of Accounts ──────────


async def svc_list_accounts(db: AsyncSession, only_active: bool = False) -> list[dict[str, Any]]:
    return await crud_list_accounts(db, only_active)


async def svc_get_accounts_tree(db: AsyncSession) -> list[dict[str, Any]]:
    rows = await crud_list_accounts(db)
    by_id: dict[int, dict[str, Any]] = {int(r["id"]): {**r, "children": []} for r in rows}  # type: ignore[call-overload]
    roots: list[dict[str, Any]] = []
    for node in by_id.values():
        pid = node.get("parent_id")
        if pid and int(pid) in by_id:
            by_id[int(pid)]["children"].append(node)
        else:
            roots.append(node)
    return roots


async def svc_create_account(db: AsyncSession, payload: "AccAccountCreate") -> dict[str, Any]:
    if payload.parent_id is not None:
        parent = await crud_get_account(db, payload.parent_id)
        if parent is None:
            raise app_error(404, ErrorCode.ACC_ACCOUNT_NOT_FOUND)
        if parent.get("is_detail"):
            # parent must become non-detail since it now has children
            await crud_update_account(db, int(parent["id"]), {"is_detail": False})  # type: ignore[call-overload]
    try:
        return await crud_create_account(
            db,
            payload.code,
            payload.title_fa,
            payload.title_en,
            payload.nature,
            payload.category,
            payload.parent_id,
            payload.is_detail,
            payload.description,
        )
    except IntegrityError as err:
        raise app_error(409, ErrorCode.ACC_ACCOUNT_CODE_TAKEN) from err


async def svc_update_account(
    db: AsyncSession, account_id: int, payload: "AccAccountUpdate"
) -> None:
    values = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    ok = await crud_update_account(db, account_id, values)
    if not ok:
        raise app_error(404, ErrorCode.ACC_ACCOUNT_NOT_FOUND)


# ────────── Journal Entries ──────────


async def _validate_entry_payload(db: AsyncSession, payload: "JournalEntryCreate") -> None:
    """Shared guard for manual create/edit: every referenced account must exist
    and be a usable detail account, and the entry must balance."""
    account_ids = {int(line.account_id) for line in payload.lines}
    for aid in account_ids:
        acc = await crud_get_account(db, aid)
        if not acc:
            raise app_error(404, ErrorCode.ACC_ACCOUNT_NOT_FOUND, account_id=aid)
        if not acc.get("is_detail"):
            raise app_error(400, ErrorCode.ACC_ACCOUNT_NOT_DETAIL, account_id=aid)
        if not acc.get("is_active"):
            raise app_error(400, ErrorCode.ACC_ACCOUNT_NOT_FOUND, account_id=aid, reason="inactive")

    # Balanced check is enforced by the schema validator; double-check for safety.
    tot_d = sum((Decimal(str(line.debit)) for line in payload.lines), Decimal("0"))
    tot_c = sum((Decimal(str(line.credit)) for line in payload.lines), Decimal("0"))
    if tot_d != tot_c:
        raise app_error(400, ErrorCode.ACC_JOURNAL_NOT_BALANCED)


async def svc_assert_period_open(db: AsyncSession, entry_date: date) -> None:
    """Guard (ACC-5 / G-36): reject any write whose ``entry_date`` falls inside a
    closed fiscal period. Backstops the per-entry status flow so a backdated entry
    cannot land in a finalized period."""
    if await crud_is_date_in_closed_period(db, entry_date):
        raise app_error(409, ErrorCode.ACC_PERIOD_CLOSED, entry_date=entry_date.isoformat())


async def svc_create_journal_entry(
    db: AsyncSession, payload: "JournalEntryCreate", created_by: int
) -> dict[str, Any]:
    await _validate_entry_payload(db, payload)
    await svc_assert_period_open(db, payload.entry_date)

    try:
        entry_id = await crud_create_journal_entry(
            db,
            entry_date=payload.entry_date,
            description=payload.description,
            journal_type=payload.journal_type,
            lines=[line.model_dump() for line in payload.lines],
            created_by=created_by,
        )
    except IntegrityError as err:
        # Entry-number retries exhausted under sustained concurrent creation —
        # ask the client to retry rather than leaking a 500.
        raise app_error(409, ErrorCode.ACC_JOURNAL_NUMBER_CONFLICT) from err
    entry = await crud_get_journal_entry(db, entry_id)
    return entry  # type: ignore[return-value]


async def svc_get_journal_entry(db: AsyncSession, entry_id: int) -> dict[str, Any]:
    entry = await crud_get_journal_entry(db, entry_id)
    if not entry:
        raise app_error(404, ErrorCode.ACC_JOURNAL_NOT_FOUND)
    return entry


async def svc_list_journal_entries(
    db: AsyncSession,
    status: str | None = None,
    journal_type: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    items, total = await crud_list_journal_entries(
        db,
        status=status,
        journal_type=journal_type,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


async def svc_confirm_entry(db: AsyncSession, entry_id: int, user_id: int) -> None:
    entry = await crud_get_journal_entry(db, entry_id)
    if not entry:
        raise app_error(404, ErrorCode.ACC_JOURNAL_NOT_FOUND)
    if entry["status"] != "draft":
        raise app_error(400, ErrorCode.ACC_JOURNAL_LOCKED)
    await crud_change_entry_status(db, entry_id, "confirmed", user_id)


async def svc_post_entry(db: AsyncSession, entry_id: int, user_id: int) -> None:
    entry = await crud_get_journal_entry(db, entry_id)
    if not entry:
        raise app_error(404, ErrorCode.ACC_JOURNAL_NOT_FOUND)
    if entry["status"] not in ("draft", "confirmed"):
        raise app_error(400, ErrorCode.ACC_JOURNAL_LOCKED)
    await svc_assert_period_open(db, cast(date, entry["entry_date"]))
    await crud_change_entry_status(db, entry_id, "posted", user_id)


# ────────── Edit / delete draft, reverse posted (ACC-3 / G-34) ──────────


async def svc_update_journal_entry(
    db: AsyncSession, entry_id: int, payload: "JournalEntryCreate"
) -> dict[str, Any]:
    """Replace a draft entry's header + lines. Only ``draft`` is editable —
    confirmed/posted entries are immutable (use reverse for posted)."""
    existing = await crud_get_journal_entry(db, entry_id)
    if not existing:
        raise app_error(404, ErrorCode.ACC_JOURNAL_NOT_FOUND)
    if existing["status"] != "draft":
        raise app_error(400, ErrorCode.ACC_JOURNAL_LOCKED)

    await _validate_entry_payload(db, payload)
    await svc_assert_period_open(db, payload.entry_date)

    old_date = existing["entry_date"]
    current_year = old_date.year if isinstance(old_date, date) else payload.entry_date.year
    try:
        await crud_update_journal_entry(
            db,
            entry_id,
            entry_date=payload.entry_date,
            description=payload.description,
            journal_type=payload.journal_type,
            lines=[line.model_dump() for line in payload.lines],
            current_year=current_year,
        )
    except IntegrityError as err:
        raise app_error(409, ErrorCode.ACC_JOURNAL_NUMBER_CONFLICT) from err
    entry = await crud_get_journal_entry(db, entry_id)
    return entry  # type: ignore[return-value]


async def svc_delete_journal_entry(db: AsyncSession, entry_id: int) -> None:
    """Delete a draft entry. Confirmed/posted entries cannot be deleted."""
    existing = await crud_get_journal_entry(db, entry_id)
    if not existing:
        raise app_error(404, ErrorCode.ACC_JOURNAL_NOT_FOUND)
    if existing["status"] != "draft":
        raise app_error(400, ErrorCode.ACC_JOURNAL_LOCKED)
    await crud_delete_journal_entry(db, entry_id)


async def svc_reverse_entry(db: AsyncSession, entry_id: int, user_id: int) -> dict[str, Any]:
    """Create a reversing (debit/credit swapped) ``adjustment`` entry for a POSTED
    entry. The reversal is a ``draft`` referencing the original via
    ``source_entity_type='reversal'`` — the admin reviews and posts it through the
    normal confirm/post flow so it lands in the trial balance. Idempotent: an
    entry already reversed cannot be reversed again."""
    original = await crud_get_journal_entry(db, entry_id)
    if not original:
        raise app_error(404, ErrorCode.ACC_JOURNAL_NOT_FOUND)
    if original["status"] != "posted":
        raise app_error(400, ErrorCode.ACC_JOURNAL_NOT_POSTED)
    if await crud_find_entry_by_source(db, "reversal", entry_id) is not None:
        raise app_error(409, ErrorCode.ACC_JOURNAL_ALREADY_REVERSED)

    lines_data = cast(list[dict[str, object]], original["lines"])
    swapped: list[dict[str, object]] = [
        {
            "account_id": int(str(line["account_id"])),
            "debit": line["credit"],
            "credit": line["debit"],
            "description": line.get("description"),
        }
        for line in lines_data
    ]
    description = f"برگشت سند شماره {original['entry_number']} — {original['description']}"[:500]
    new_id = await crud_create_journal_entry(
        db,
        entry_date=datetime.now(UTC).date(),
        description=description,
        journal_type="adjustment",
        lines=swapped,
        created_by=user_id,
        source_entity_type="reversal",
        source_entity_id=entry_id,
        is_auto_generated=False,
    )
    entry = await crud_get_journal_entry(db, new_id)
    return entry  # type: ignore[return-value]


# ────────── Trial Balance ──────────


async def svc_trial_balance(
    db: AsyncSession, from_date: date | None, to_date: date | None
) -> list[dict[str, Any]]:
    return await crud_trial_balance(db, from_date, to_date)


# ────────── Financial Reports (ACC-4 / G-35) ──────────


async def svc_account_ledger(
    db: AsyncSession, account_id: int, from_date: date | None, to_date: date | None
) -> dict[str, Any]:
    """دفتر معین — transaction-level ledger for one account with a running balance."""
    meta = await crud_get_account_meta(db, account_id)
    if meta is None:
        raise app_error(404, ErrorCode.ACC_ACCOUNT_NOT_FOUND)

    opening = (
        await crud_account_opening_balance(db, account_id, from_date) if from_date else Decimal("0")
    )
    lines = await crud_account_ledger_lines(db, account_id, from_date, to_date)

    running = opening
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    rows: list[dict[str, Any]] = []
    for line in lines:
        debit = Decimal(str(line["debit"]))
        credit = Decimal(str(line["credit"]))
        running += debit - credit
        total_debit += debit
        total_credit += credit
        line_desc = line["line_description"]
        rows.append(
            {
                "entry_id": int(line["entry_id"]),  # type: ignore[call-overload]
                "entry_number": int(line["entry_number"]),  # type: ignore[call-overload]
                "entry_date": line["entry_date"],
                "description": str(line_desc) if line_desc else str(line["entry_description"]),
                "debit": debit,
                "credit": credit,
                "balance": running,
            }
        )

    return {
        "account_id": int(meta["id"]),  # type: ignore[call-overload]
        "account_code": str(meta["code"]),
        "account_title_fa": str(meta["title_fa"]),
        "category": str(meta["category"]),
        "nature": str(meta["nature"]),
        "from_date": from_date,
        "to_date": to_date,
        "opening_balance": opening,
        "rows": rows,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "closing_balance": opening + total_debit - total_credit,
    }


async def svc_balance_sheet(db: AsyncSession, as_of: date) -> dict[str, Any]:
    """ترازنامه — asset / liability / equity aggregation as of a date.

    Revenue and expense accounts are not closed in v1 (ACC-5), so the current
    period result (net income) is folded into equity. Without it the sheet would
    never balance while income-statement accounts carry balances.
    """
    rows = await crud_trial_balance(db, None, as_of)

    assets: list[dict[str, Any]] = []
    liabilities: list[dict[str, Any]] = []
    equity: list[dict[str, Any]] = []
    total_assets = Decimal("0")
    total_liabilities = Decimal("0")
    total_equity_base = Decimal("0")
    net_income = Decimal("0")

    for r in rows:
        category = str(r["category"])
        balance = Decimal(str(r["balance"]))  # debit_sum − credit_sum
        line = {
            "account_id": int(r["account_id"]),  # type: ignore[call-overload]
            "account_code": str(r["account_code"]),
            "account_title_fa": str(r["account_title_fa"]),
        }
        if category == "asset":
            line["amount"] = balance
            assets.append(line)
            total_assets += balance
        elif category == "liability":
            line["amount"] = -balance
            liabilities.append(line)
            total_liabilities += -balance
        elif category == "equity":
            line["amount"] = -balance
            equity.append(line)
            total_equity_base += -balance
        elif category == "revenue":
            net_income += -balance  # credit − debit
        elif category == "expense":
            net_income += -balance  # subtract expense (balance is debit − credit, positive)

    total_equity = total_equity_base + net_income
    total_liabilities_and_equity = total_liabilities + total_equity
    return {
        "as_of": as_of,
        "assets": assets,
        "total_assets": total_assets,
        "liabilities": liabilities,
        "total_liabilities": total_liabilities,
        "equity": equity,
        "total_equity_base": total_equity_base,
        "net_income": net_income,
        "total_equity": total_equity,
        "total_liabilities_and_equity": total_liabilities_and_equity,
        "is_balanced": total_assets == total_liabilities_and_equity,
    }


async def svc_income_statement(
    db: AsyncSession, from_date: date | None, to_date: date | None
) -> dict[str, Any]:
    """صورت سود و زیان — revenue / expense aggregation over a period + net result."""
    rows = await crud_trial_balance(db, from_date, to_date)

    revenues: list[dict[str, Any]] = []
    expenses: list[dict[str, Any]] = []
    total_revenue = Decimal("0")
    total_expense = Decimal("0")

    for r in rows:
        category = str(r["category"])
        balance = Decimal(str(r["balance"]))  # debit_sum − credit_sum
        line = {
            "account_id": int(r["account_id"]),  # type: ignore[call-overload]
            "account_code": str(r["account_code"]),
            "account_title_fa": str(r["account_title_fa"]),
        }
        if category == "revenue":
            amount = -balance  # credit − debit
            line["amount"] = amount
            revenues.append(line)
            total_revenue += amount
        elif category == "expense":
            amount = balance  # debit − credit
            line["amount"] = amount
            expenses.append(line)
            total_expense += amount

    return {
        "from_date": from_date,
        "to_date": to_date,
        "revenues": revenues,
        "total_revenue": total_revenue,
        "expenses": expenses,
        "total_expense": total_expense,
        "net_income": total_revenue - total_expense,
    }


# ────────── Auto-posting of domain events (ACC-1 / G-32) ──────────

# Logical account name -> (SYSTEM_SETTING key, fallback CoA code).
# Account codes live in SYSTEM_SETTING (Configuration Discipline) so finance
# can re-map a posting target without a deploy; the fallback matches the
# default Chart of Accounts seeded by ``svc_seed_default_coa``.
_AUTO_ACCOUNT_SETTINGS: dict[str, tuple[str, str]] = {
    "gateway": ("accounting.account_gateway", "1102"),
    "host_payable": ("accounting.account_host_payable", "2101"),
    "commission_revenue": ("accounting.account_commission_revenue", "4101"),
    "setup_fee_revenue": ("accounting.account_setup_fee_revenue", "4102"),
    "invitation_revenue": ("accounting.account_invitation_revenue", "4103"),
    "company_bank": ("accounting.account_company_bank", "1103"),
}

_AUTO_POSTING_ENABLED_KEY = "accounting.auto_posting_enabled"
_SYSTEM_ACTOR_KEY = "accounting.system_actor_user_id"


async def _read_setting(db: AsyncSession, key: str, default: Any) -> Any:
    """Read a SYSTEM_SETTING value, falling back to ``default`` on any miss.

    The ``value`` column is JSON-typed so it already round-trips as bool/int/str.
    Never raises — a settings hiccup must not break a money-flow side effect.
    """
    try:
        from operations.admin.system_setting.crud import crud_get_setting

        row = await crud_get_setting(db, key)
        if row is None:
            return default
        return row["value"]
    except Exception as err:  # pragma: no cover - defensive
        logger.debug("Could not read system_setting '%s' (using default): %s", key, err)
        return default


async def _resolve_account_id(db: AsyncSession, logical_name: str) -> int:
    """Map a logical account name to a usable detail account id via SYSTEM_SETTING."""
    setting_key, default_code = _AUTO_ACCOUNT_SETTINGS[logical_name]
    code = str(await _read_setting(db, setting_key, default_code))
    acc = await crud_get_account_by_code(db, code)
    if acc is None:
        raise app_error(500, ErrorCode.ACC_ACCOUNT_NOT_FOUND, reason=f"code={code}")
    if not acc.get("is_detail") or not acc.get("is_active"):
        raise app_error(500, ErrorCode.ACC_ACCOUNT_NOT_DETAIL, reason=f"code={code}")
    return int(str(acc["id"]))


async def svc_post_auto_entry(
    db: AsyncSession,
    *,
    journal_type: str,
    source_entity_type: str,
    source_entity_id: int,
    description: str,
    lines: list[dict[str, Any]],
    entry_date: date | None = None,
    entity_snapshot: dict[str, object] | None = None,
) -> int | None:
    """Create and POST an auto-generated, balanced journal entry for a domain event.

    ``lines`` items are ``{"account": <logical-name>, "debit": int}`` or
    ``{"account": <logical-name>, "credit": int}``. Zero-amount lines are dropped
    (callers omit e.g. a zero-commission line). Idempotent: a second call for the
    same ``(source_entity_type, source_entity_id)`` returns the existing entry id
    without creating a duplicate.

    Returns the entry id, or ``None`` if auto-posting is disabled by setting.
    Raises ``app_error`` on misconfiguration (missing/unusable account, unbalanced
    lines) — the ``svc_try_post_auto_entry`` wrapper isolates that from money flow.
    """
    if not bool(await _read_setting(db, _AUTO_POSTING_ENABLED_KEY, True)):
        return None

    existing = await crud_find_auto_entry_by_source(db, source_entity_type, source_entity_id)
    if existing is not None:
        return existing

    # A finalized period must not receive new auto entries. The svc_try_ wrapper
    # logs + skips this so the money flow stays the source of truth (reconcilable
    # by reopening the period), instead of unbalancing closed books.
    await svc_assert_period_open(db, entry_date or datetime.now(UTC).date())

    resolved: list[dict[str, object]] = []
    total_d = 0
    total_c = 0
    for line in lines:
        debit = int(line.get("debit") or 0)
        credit = int(line.get("credit") or 0)
        if debit == 0 and credit == 0:
            continue
        account_id = await _resolve_account_id(db, str(line["account"]))
        resolved.append(
            {
                "account_id": account_id,
                "debit": debit,
                "credit": credit,
                "description": line.get("description"),
            }
        )
        total_d += debit
        total_c += credit

    if not resolved:
        raise app_error(400, ErrorCode.ACC_JOURNAL_NOT_BALANCED, reason="no lines")
    if total_d != total_c:
        raise app_error(400, ErrorCode.ACC_JOURNAL_NOT_BALANCED)

    actor_id = int(await _read_setting(db, _SYSTEM_ACTOR_KEY, 0))
    entry_id = await crud_create_journal_entry(
        db,
        entry_date=entry_date or datetime.now(UTC).date(),
        description=description,
        journal_type=journal_type,
        lines=resolved,
        created_by=actor_id,
        source_entity_type=source_entity_type,
        source_entity_id=source_entity_id,
        entity_snapshot=entity_snapshot,
        is_auto_generated=True,
    )
    # Auto entries reflect real money already moved — post immediately so they
    # land in the trial balance without a manual confirm/post step.
    await crud_change_entry_status(db, entry_id, "posted", actor_id)
    return entry_id


async def svc_try_post_auto_entry(
    db: AsyncSession,
    *,
    journal_type: str,
    source_entity_type: str,
    source_entity_id: int,
    description: str,
    lines: list[dict[str, Any]],
    entry_date: date | None = None,
    entity_snapshot: dict[str, object] | None = None,
) -> int | None:
    """Best-effort wrapper around ``svc_post_auto_entry`` for use inside money-flow
    transactions (gift paid, settlement paid, refund finalized).

    Runs the posting inside a SAVEPOINT so a failure (misconfigured account,
    unbalanced lines, DB hiccup) rolls back only the accounting write and never
    the surrounding domain transaction. Failures are logged, never raised — the
    money flow is the source of truth; a missed entry is reconcilable later.
    """
    try:
        async with db.begin_nested():
            return await svc_post_auto_entry(
                db,
                journal_type=journal_type,
                source_entity_type=source_entity_type,
                source_entity_id=source_entity_id,
                description=description,
                lines=lines,
                entry_date=entry_date,
                entity_snapshot=entity_snapshot,
            )
    except Exception as err:  # pragma: no cover - defensive
        logger.error(
            "Auto journal-entry failed for %s#%s (type=%s): %s",
            source_entity_type,
            source_entity_id,
            journal_type,
            err,
        )
        return None


# ────────── Fiscal periods + year-end close (ACC-5 / G-36) ──────────

_RETAINED_EARNINGS_KEY = "accounting.account_retained_earnings"
_RETAINED_EARNINGS_DEFAULT = "3201"


async def svc_list_fiscal_periods(db: AsyncSession) -> list[dict[str, Any]]:
    return await crud_list_fiscal_periods(db)


async def svc_create_fiscal_period(db: AsyncSession, year: int, month: int) -> dict[str, Any]:
    """Register an open period so it can later be closed. ``month`` 0 = annual,
    1-12 = monthly. Duplicate (year, month) → 409."""
    try:
        period_id = await crud_create_fiscal_period(db, year, month)
    except IntegrityError as err:
        raise app_error(409, ErrorCode.ACC_PERIOD_EXISTS) from err
    period = await crud_get_fiscal_period(db, period_id)
    return period  # type: ignore[return-value]


async def _generate_closing_entry(db: AsyncSession, year: int, actor_id: int) -> int | None:
    """Build + post the year-end closing entry: zero every revenue/expense detail
    account into retained earnings. Returns the entry id, or None when the year
    had no profit-and-loss activity (nothing to close). Idempotent per year via
    the ``period_close`` source linkage."""
    existing = await crud_find_entry_by_source(db, "period_close", year)
    if existing is not None:
        return existing

    rows = await crud_trial_balance(db, date(year, 1, 1), date(year, 12, 31))
    lines: list[dict[str, object]] = []
    net = Decimal("0")  # revenue − expense = net income
    for r in rows:
        category = str(r["category"])
        balance = Decimal(str(r["balance"]))  # debit − credit
        account_id = int(str(r["account_id"]))
        if category == "revenue" and balance != 0:
            amount = -balance  # credit − debit (a revenue account carries a credit balance)
            lines.append({"account_id": account_id, "debit": amount, "credit": Decimal("0")})
            net += amount
        elif category == "expense" and balance != 0:
            amount = balance  # debit − credit (an expense account carries a debit balance)
            lines.append({"account_id": account_id, "debit": Decimal("0"), "credit": amount})
            net -= amount

    if not lines:
        return None  # no P&L activity — close the period without an entry

    code = str(await _read_setting(db, _RETAINED_EARNINGS_KEY, _RETAINED_EARNINGS_DEFAULT))
    re_acc = await crud_get_account_by_code(db, code)
    if re_acc is None or not re_acc.get("is_detail") or not re_acc.get("is_active"):
        raise app_error(
            500, ErrorCode.ACC_ACCOUNT_NOT_FOUND, reason=f"retained_earnings code={code}"
        )
    re_id = int(str(re_acc["id"]))
    if net > 0:  # profit → credit retained earnings
        lines.append({"account_id": re_id, "debit": Decimal("0"), "credit": net})
    elif net < 0:  # loss → debit retained earnings
        lines.append({"account_id": re_id, "debit": -net, "credit": Decimal("0")})

    entry_id = await crud_create_journal_entry(
        db,
        entry_date=date(year, 12, 31),
        description=f"سند اختتامیه سال {year} — انتقال سود/زیان به سود انباشته"[:500],
        journal_type="closing",
        lines=lines,
        created_by=actor_id,
        source_entity_type="period_close",
        source_entity_id=year,
        is_auto_generated=True,
    )
    # The closing entry reflects a finalized period-end state — post it directly so
    # it lands in the ledger before the period is locked.
    await crud_change_entry_status(db, entry_id, "posted", actor_id)
    return entry_id


async def svc_close_fiscal_period(db: AsyncSession, period_id: int, user_id: int) -> dict[str, Any]:
    """Close a period. The annual period (month=0) also generates + posts the
    closing entry; a monthly period is a lock only. Already-closed → 409."""
    period = await crud_get_fiscal_period(db, period_id)
    if period is None:
        raise app_error(404, ErrorCode.ACC_PERIOD_NOT_FOUND)
    if str(period["status"]) == PERIOD_STATUS_CLOSED:
        raise app_error(409, ErrorCode.ACC_PERIOD_ALREADY_CLOSED)

    closing_entry_id: int | None = None
    if int(str(period["month"])) == PERIOD_MONTH_ANNUAL:
        closing_entry_id = await _generate_closing_entry(db, int(str(period["year"])), user_id)

    await crud_set_period_status(
        db,
        period_id,
        PERIOD_STATUS_CLOSED,
        closed_by_user_id=user_id,
        closing_entry_id=closing_entry_id,
    )
    updated = await crud_get_fiscal_period(db, period_id)
    return updated  # type: ignore[return-value]


async def svc_reopen_fiscal_period(db: AsyncSession, period_id: int) -> dict[str, Any]:
    """Reopen a closed period (super_admin escape hatch). A linked closing entry
    is deleted — reopening is the controlled inverse of the close transfer, so the
    ledger returns to its pre-close state. Not-closed → 409."""
    period = await crud_get_fiscal_period(db, period_id)
    if period is None:
        raise app_error(404, ErrorCode.ACC_PERIOD_NOT_FOUND)
    if str(period["status"]) != PERIOD_STATUS_CLOSED:
        raise app_error(409, ErrorCode.ACC_PERIOD_NOT_CLOSED)

    entry_id = period["closing_entry_id"]
    if entry_id is not None:
        # Clear the FK first (SET NULL would also do it, but be explicit), then drop
        # the system-generated closing entry. Its lines cascade via ondelete=CASCADE.
        await crud_set_period_status(db, period_id, PERIOD_STATUS_OPEN)
        await crud_delete_journal_entry(db, int(str(entry_id)))
    else:
        await crud_set_period_status(db, period_id, PERIOD_STATUS_OPEN)
    updated = await crud_get_fiscal_period(db, period_id)
    return updated  # type: ignore[return-value]


# ────────── Seed default Chart of Accounts ──────────


_DEFAULT_COA: list[tuple[str, str, str, str, str, bool]] = [
    # (code, title_fa, category, nature, parent_code, is_detail)
    ("1", "دارایی‌ها", "asset", "debtor", "", False),
    ("11", "دارایی‌های جاری", "asset", "debtor", "1", False),
    ("1101", "صندوق نقدی آیینو", "asset", "debtor", "11", True),
    ("1102", "حساب درگاه پرداخت", "asset", "debtor", "11", True),
    ("1103", "حساب بانکی شرکت", "asset", "debtor", "11", True),
    ("1104", "حساب‌های دریافتنی از میزبان‌ها", "asset", "debtor", "11", True),
    ("2", "بدهی‌ها", "liability", "creditor", "", False),
    ("21", "بدهی‌های جاری", "liability", "creditor", "2", False),
    ("2101", "تعهد تسویه به میزبان‌ها", "liability", "creditor", "21", True),
    ("2102", "تعهد بازگشت وجه (Refund)", "liability", "creditor", "21", True),
    ("3", "حقوق صاحبان سهام", "equity", "creditor", "", False),
    ("3101", "سرمایه‌ی اولیه", "equity", "creditor", "3", True),
    ("3201", "سود انباشته", "equity", "creditor", "3", True),
    ("4", "درآمدها", "revenue", "creditor", "", False),
    ("4101", "درآمد کارمزد هدیه", "revenue", "creditor", "4", True),
    # Each fee Aeino charges gets its own detail account rather than sharing
    # 4101. The income statement is the only place the three can be told apart —
    # netted into one line, «درآمد کارمزد» stops answering which product earned
    # it, which is exactly the question the finance dashboard's three tiles ask.
    ("4102", "درآمد کارمزد ثبت مراسم", "revenue", "creditor", "4", True),
    ("4103", "درآمد کارمزد دعوت‌نامه", "revenue", "creditor", "4", True),
    ("5", "هزینه‌ها", "expense", "debtor", "", False),
    ("5101", "کارمزد درگاه پرداخت", "expense", "debtor", "5", True),
    ("5102", "هزینه پیامک", "expense", "debtor", "5", True),
    ("5103", "هزینه‌های عمومی", "expense", "debtor", "5", True),
]


async def svc_seed_default_coa(db: AsyncSession) -> int:
    """Idempotent seed of the default Chart of Accounts."""
    from sqlalchemy import select

    from .models import AccAccount

    inserted = 0
    code_to_id: dict[str, int] = {}

    # Get existing codes
    existing = (await db.execute(select(AccAccount.code, AccAccount.id))).mappings().all()
    for r in existing:
        code_to_id[str(r["code"])] = int(r["id"])

    for code, title_fa, category, nature, parent_code, is_detail in _DEFAULT_COA:
        if code in code_to_id:
            continue
        parent_id = code_to_id.get(parent_code) if parent_code else None
        acc = await crud_create_account(
            db, code, title_fa, None, nature, category, parent_id, is_detail, None
        )
        code_to_id[code] = int(acc["id"])  # type: ignore[call-overload]
        inserted += 1
    return inserted
