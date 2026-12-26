"""CRUD layer for the accounting module."""

from datetime import UTC, date
from decimal import Decimal

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .models import (
    PERIOD_STATUS_CLOSED,
    AccAccount,
    AccFiscalPeriod,
    AccJournalEntry,
    AccJournalLine,
)

# Name of the DB unique constraint that guards per-year entry-number uniqueness.
# Only collisions on THIS constraint are retried — any other IntegrityError
# (FK, line-number uniqueness) is a real error and re-raised immediately.
_ENTRY_NUMBER_CONSTRAINT = "uq_acc_jour_year_number"

# Bounded optimistic-concurrency retry for the per-year entry number. The number
# is allocated as MAX(entry_number)+1 and guarded by UNIQUE(year_part,
# entry_number); a concurrent insert that grabs the same number makes the flush
# raise IntegrityError, on which we recompute and retry. Technical robustness
# bound (tier 3) — not an operator-tunable policy.
MAX_ENTRY_NUMBER_RETRIES = 5

# ─────────────── Chart of Accounts ───────────────


async def crud_list_accounts(
    db: AsyncSession, only_active: bool = False
) -> list[dict[str, object]]:
    stmt = select(
        AccAccount.id,
        AccAccount.code,
        AccAccount.title_fa,
        AccAccount.title_en,
        AccAccount.nature,
        AccAccount.category,
        AccAccount.parent_id,
        AccAccount.level,
        AccAccount.is_active,
        AccAccount.is_detail,
        AccAccount.description,
    ).order_by(AccAccount.code)
    if only_active:
        stmt = stmt.where(AccAccount.is_active.is_(True))
    stmt = stmt.limit(500)
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_get_account_by_code(db: AsyncSession, code: str) -> dict[str, object] | None:
    stmt = select(
        AccAccount.id,
        AccAccount.code,
        AccAccount.is_detail,
        AccAccount.is_active,
    ).where(AccAccount.code == code)
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_get_account(db: AsyncSession, account_id: int) -> dict[str, object] | None:
    stmt = select(
        AccAccount.id,
        AccAccount.code,
        AccAccount.title_fa,
        AccAccount.parent_id,
        AccAccount.level,
        AccAccount.is_detail,
        AccAccount.is_active,
        AccAccount.category,
        AccAccount.nature,
    ).where(AccAccount.id == account_id)
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_create_account(
    db: AsyncSession,
    code: str,
    title_fa: str,
    title_en: str | None,
    nature: str,
    category: str,
    parent_id: int | None,
    is_detail: bool,
    description: str | None,
) -> dict[str, object]:
    parent_level = 0
    if parent_id:
        parent = await crud_get_account(db, parent_id)
        if parent:
            parent_level = int(parent["level"])  # type: ignore[call-overload]  # RowMapping int
    acc = AccAccount(
        code=code,
        title_fa=title_fa,
        title_en=title_en,
        nature=nature,
        category=category,
        parent_id=parent_id,
        level=parent_level + 1,
        is_detail=is_detail,
        description=description,
        is_active=True,
    )
    db.add(acc)
    await db.flush()
    return {
        "id": int(acc.id),
        "code": code,
        "title_fa": title_fa,
        "category": category,
        "nature": nature,
        "parent_id": parent_id,
        "level": acc.level,
        "is_active": True,
        "is_detail": is_detail,
    }


async def crud_update_account(
    db: AsyncSession,
    account_id: int,
    values: dict[str, object],
) -> bool:
    if not values:
        return True
    result = await db.execute(
        update(AccAccount).where(AccAccount.id == account_id).values(**values)
    )
    return bool(result.rowcount)


# ─────────────── Journal Entries ───────────────


async def crud_next_entry_number(db: AsyncSession, year: int) -> int:
    """Sequential per calendar year of entry_date — keeps each year clean."""
    start = date(year, 1, 1)
    end = date(year + 1, 1, 1)
    stmt = select(func.coalesce(func.max(AccJournalEntry.entry_number), 0)).where(
        AccJournalEntry.entry_date >= start, AccJournalEntry.entry_date < end
    )
    return int((await db.execute(stmt)).scalar_one()) + 1


async def crud_create_journal_entry(
    db: AsyncSession,
    *,
    entry_date: date,
    description: str,
    journal_type: str,
    lines: list[dict[str, object]],
    created_by: int,
    source_entity_type: str | None = None,
    source_entity_id: int | None = None,
    entity_snapshot: dict[str, object] | None = None,
    is_auto_generated: bool = False,
) -> int:
    total_d = sum((Decimal(str(row["debit"])) for row in lines), Decimal("0"))
    total_c = sum((Decimal(str(row["credit"])) for row in lines), Decimal("0"))

    # Allocate the per-year number and insert inside a SAVEPOINT. A concurrent
    # insert that grabbed the same (year, number) trips the unique constraint;
    # roll back the SAVEPOINT, recompute the number, and retry up to N times.
    last_error: IntegrityError | None = None
    for _attempt in range(MAX_ENTRY_NUMBER_RETRIES):
        try:
            async with db.begin_nested():
                entry_number = await crud_next_entry_number(db, entry_date.year)
                entry = AccJournalEntry(
                    entry_number=entry_number,
                    entry_date=entry_date,
                    description=description,
                    journal_type=journal_type,
                    status="draft",
                    total_debit=total_d,
                    total_credit=total_c,
                    created_by_user_id=created_by,
                    source_entity_type=source_entity_type,
                    source_entity_id=source_entity_id,
                    entity_snapshot=entity_snapshot,
                    is_auto_generated=is_auto_generated,
                )
                db.add(entry)
                await db.flush()
                db.add_all(
                    [
                        AccJournalLine(
                            journal_entry_id=int(entry.id),
                            account_id=int(line["account_id"]),  # type: ignore[call-overload]  # caller-supplied int
                            line_number=i,
                            description=line.get("description"),
                            debit=Decimal(str(line.get("debit") or 0)),
                            credit=Decimal(str(line.get("credit") or 0)),
                        )
                        for i, line in enumerate(lines, start=1)
                    ]
                )
                await db.flush()
                return int(entry.id)
        except IntegrityError as err:
            # Only retry the entry-number collision; any other integrity error
            # (FK, line-number uniqueness) is a real bug — surface it at once.
            if _ENTRY_NUMBER_CONSTRAINT not in str(err.orig):
                raise
            last_error = err
            continue

    # Retries exhausted under sustained contention — let the caller translate.
    assert last_error is not None
    raise last_error


async def crud_get_journal_entry(db: AsyncSession, entry_id: int) -> dict[str, object] | None:
    stmt = select(
        AccJournalEntry.id,
        AccJournalEntry.entry_number,
        AccJournalEntry.entry_date,
        AccJournalEntry.description,
        AccJournalEntry.journal_type,
        AccJournalEntry.status,
        AccJournalEntry.total_debit,
        AccJournalEntry.total_credit,
        AccJournalEntry.is_auto_generated,
        AccJournalEntry.created_by_user_id,
        AccJournalEntry.confirmed_at,
        AccJournalEntry.posted_at,
        AccJournalEntry.created_at,
    ).where(AccJournalEntry.id == entry_id)
    row = (await db.execute(stmt)).mappings().first()
    if not row:
        return None
    entry = dict(row)
    lines_stmt = (
        select(
            AccJournalLine.id,
            AccJournalLine.journal_entry_id,
            AccJournalLine.account_id,
            AccJournalLine.line_number,
            AccJournalLine.description,
            AccJournalLine.debit,
            AccJournalLine.credit,
            AccAccount.code.label("account_code"),
            AccAccount.title_fa.label("account_title_fa"),
        )
        .join(AccAccount, AccAccount.id == AccJournalLine.account_id)
        .where(AccJournalLine.journal_entry_id == entry_id)
        .order_by(AccJournalLine.line_number)
    )
    lines = (await db.execute(lines_stmt)).mappings().all()
    entry["lines"] = [dict(row) for row in lines]
    return entry


async def crud_find_auto_entry_by_source(
    db: AsyncSession, source_entity_type: str, source_entity_id: int
) -> int | None:
    """Return the id of an existing auto-generated entry for this source pair,
    or None. Backs the idempotency guard for domain-event auto-posting."""
    stmt = (
        select(AccJournalEntry.id)
        .where(
            AccJournalEntry.is_auto_generated.is_(True),
            AccJournalEntry.source_entity_type == source_entity_type,
            AccJournalEntry.source_entity_id == source_entity_id,
        )
        .limit(1)
    )
    row = (await db.execute(stmt)).first()
    return int(row[0]) if row else None


async def crud_find_entry_by_source(
    db: AsyncSession, source_entity_type: str, source_entity_id: int
) -> int | None:
    """Return the id of any entry referencing this source pair (regardless of
    ``is_auto_generated``), or None. Backs the reversal idempotency guard."""
    stmt = (
        select(AccJournalEntry.id)
        .where(
            AccJournalEntry.source_entity_type == source_entity_type,
            AccJournalEntry.source_entity_id == source_entity_id,
        )
        .limit(1)
    )
    row = (await db.execute(stmt)).first()
    return int(row[0]) if row else None


async def crud_update_journal_entry(
    db: AsyncSession,
    entry_id: int,
    *,
    entry_date: date,
    description: str,
    journal_type: str,
    lines: list[dict[str, object]],
    current_year: int,
) -> None:
    """Replace a draft entry's header + lines in place. Callers guarantee the
    entry is still ``draft``. If ``entry_date`` moves to a different year, the
    per-year ``entry_number`` may collide there, so it is reallocated under the
    same SAVEPOINT+retry as creation (guarded by ``uq_acc_jour_year_number``)."""
    total_d = sum((Decimal(str(row["debit"])) for row in lines), Decimal("0"))
    total_c = sum((Decimal(str(row["credit"])) for row in lines), Decimal("0"))

    last_error: IntegrityError | None = None
    for _attempt in range(MAX_ENTRY_NUMBER_RETRIES):
        try:
            async with db.begin_nested():
                values: dict[str, object] = {
                    "entry_date": entry_date,
                    "description": description,
                    "journal_type": journal_type,
                    "total_debit": total_d,
                    "total_credit": total_c,
                }
                if entry_date.year != current_year:
                    values["entry_number"] = await crud_next_entry_number(db, entry_date.year)
                await db.execute(
                    update(AccJournalEntry).where(AccJournalEntry.id == entry_id).values(**values)
                )
                await db.execute(
                    delete(AccJournalLine).where(AccJournalLine.journal_entry_id == entry_id)
                )
                db.add_all(
                    [
                        AccJournalLine(
                            journal_entry_id=entry_id,
                            account_id=int(line["account_id"]),  # type: ignore[call-overload]  # caller-supplied int
                            line_number=i,
                            description=line.get("description"),
                            debit=Decimal(str(line.get("debit") or 0)),
                            credit=Decimal(str(line.get("credit") or 0)),
                        )
                        for i, line in enumerate(lines, start=1)
                    ]
                )
                await db.flush()
                return
        except IntegrityError as err:
            if _ENTRY_NUMBER_CONSTRAINT not in str(err.orig):
                raise
            last_error = err
            continue

    assert last_error is not None
    raise last_error


async def crud_delete_journal_entry(db: AsyncSession, entry_id: int) -> bool:
    """Delete an entry; its lines cascade via the FK ``ondelete=CASCADE``."""
    result = await db.execute(delete(AccJournalEntry).where(AccJournalEntry.id == entry_id))
    return bool(result.rowcount)


async def crud_list_journal_entries(
    db: AsyncSession,
    *,
    status: str | None = None,
    journal_type: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[dict[str, object]], int]:
    base = (
        select(
            AccJournalEntry.id,
            AccJournalEntry.entry_number,
            AccJournalEntry.entry_date,
            AccJournalEntry.description,
            AccJournalEntry.journal_type,
            AccJournalEntry.status,
            AccJournalEntry.total_debit,
            AccJournalEntry.total_credit,
            func.count(AccJournalLine.id).label("lines_count"),
        )
        .outerjoin(AccJournalLine, AccJournalLine.journal_entry_id == AccJournalEntry.id)
        .group_by(AccJournalEntry.id)
    )
    filters = []
    if status:
        filters.append(AccJournalEntry.status == status)
    if journal_type:
        filters.append(AccJournalEntry.journal_type == journal_type)
    if from_date:
        filters.append(AccJournalEntry.entry_date >= from_date)
    if to_date:
        filters.append(AccJournalEntry.entry_date <= to_date)
    if filters:
        base = base.where(*filters)

    # count total (independent of grouping)
    count_base = select(func.count()).select_from(AccJournalEntry)
    if filters:
        count_base = count_base.where(*filters)
    total = int((await db.execute(count_base)).scalar_one())

    offset = max(0, (page - 1) * page_size)
    stmt = (
        base.order_by(AccJournalEntry.entry_date.desc(), AccJournalEntry.entry_number.desc())
        .offset(offset)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows], total


async def crud_change_entry_status(
    db: AsyncSession,
    entry_id: int,
    new_status: str,
    user_id: int,
) -> bool:
    values: dict[str, object] = {"status": new_status}
    from datetime import datetime

    if new_status == "confirmed":
        values["confirmed_by_user_id"] = user_id
        values["confirmed_at"] = datetime.now(UTC)
    elif new_status == "posted":
        values["posted_by_user_id"] = user_id
        values["posted_at"] = datetime.now(UTC)
    result = await db.execute(
        update(AccJournalEntry).where(AccJournalEntry.id == entry_id).values(**values)
    )
    return bool(result.rowcount)


# ─────────────── Trial Balance ───────────────


async def crud_trial_balance(
    db: AsyncSession, from_date: date | None, to_date: date | None
) -> list[dict[str, object]]:
    stmt = (
        select(
            AccAccount.id.label("account_id"),
            AccAccount.code.label("account_code"),
            AccAccount.title_fa.label("account_title_fa"),
            AccAccount.category,
            func.coalesce(func.sum(AccJournalLine.debit), 0).label("debit_sum"),
            func.coalesce(func.sum(AccJournalLine.credit), 0).label("credit_sum"),
        )
        .select_from(AccAccount)
        .outerjoin(AccJournalLine, AccJournalLine.account_id == AccAccount.id)
        .outerjoin(AccJournalEntry, AccJournalEntry.id == AccJournalLine.journal_entry_id)
        .where(AccAccount.is_detail.is_(True))
        .group_by(AccAccount.id)
        .order_by(AccAccount.code)
    )
    filters = [AccJournalEntry.status == "posted"]
    if from_date:
        filters.append(AccJournalEntry.entry_date >= from_date)
    if to_date:
        filters.append(AccJournalEntry.entry_date <= to_date)
    stmt = stmt.where(*filters) if filters else stmt
    rows = (await db.execute(stmt)).mappings().all()
    return [
        {
            "account_id": int(r["account_id"]),
            "account_code": str(r["account_code"]),
            "account_title_fa": str(r["account_title_fa"]),
            "category": str(r["category"]),
            "debit_sum": Decimal(str(r["debit_sum"])),
            "credit_sum": Decimal(str(r["credit_sum"])),
            "balance": Decimal(str(r["debit_sum"])) - Decimal(str(r["credit_sum"])),
        }
        for r in rows
    ]


# ─────────────── Account Ledger (دفتر معین) ───────────────


async def crud_get_account_meta(db: AsyncSession, account_id: int) -> dict[str, object] | None:
    stmt = select(
        AccAccount.id,
        AccAccount.code,
        AccAccount.title_fa,
        AccAccount.category,
        AccAccount.nature,
        AccAccount.is_detail,
    ).where(AccAccount.id == account_id)
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_account_opening_balance(
    db: AsyncSession, account_id: int, before_date: date
) -> Decimal:
    """Σ(debit − credit) of posted lines for the account with entry_date < before_date."""
    stmt = (
        select(
            func.coalesce(func.sum(AccJournalLine.debit), 0).label("debit_sum"),
            func.coalesce(func.sum(AccJournalLine.credit), 0).label("credit_sum"),
        )
        .select_from(AccJournalLine)
        .join(AccJournalEntry, AccJournalEntry.id == AccJournalLine.journal_entry_id)
        .where(
            AccJournalLine.account_id == account_id,
            AccJournalEntry.status == "posted",
            AccJournalEntry.entry_date < before_date,
        )
    )
    row = (await db.execute(stmt)).mappings().first()
    if row is None:
        return Decimal("0")
    return Decimal(str(row["debit_sum"])) - Decimal(str(row["credit_sum"]))


async def crud_account_ledger_lines(
    db: AsyncSession, account_id: int, from_date: date | None, to_date: date | None
) -> list[dict[str, object]]:
    """Posted journal lines for the account in [from_date, to_date], chronologically ordered."""
    stmt = (
        select(
            AccJournalEntry.id.label("entry_id"),
            AccJournalEntry.entry_number,
            AccJournalEntry.entry_date,
            AccJournalEntry.description.label("entry_description"),
            AccJournalLine.description.label("line_description"),
            AccJournalLine.debit,
            AccJournalLine.credit,
        )
        .select_from(AccJournalLine)
        .join(AccJournalEntry, AccJournalEntry.id == AccJournalLine.journal_entry_id)
        .where(
            AccJournalLine.account_id == account_id,
            AccJournalEntry.status == "posted",
        )
        .order_by(
            AccJournalEntry.entry_date,
            AccJournalEntry.entry_number,
            AccJournalLine.line_number,
        )
    )
    if from_date:
        stmt = stmt.where(AccJournalEntry.entry_date >= from_date)
    if to_date:
        stmt = stmt.where(AccJournalEntry.entry_date <= to_date)
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


# ─────────────── Fiscal Periods (ACC-5 / G-36) ───────────────


_PERIOD_COLUMNS = (
    AccFiscalPeriod.id,
    AccFiscalPeriod.year,
    AccFiscalPeriod.month,
    AccFiscalPeriod.status,
    AccFiscalPeriod.closed_at,
    AccFiscalPeriod.closed_by_user_id,
    AccFiscalPeriod.closing_entry_id,
    AccFiscalPeriod.created_at,
)


async def crud_list_fiscal_periods(db: AsyncSession) -> list[dict[str, object]]:
    stmt = select(*_PERIOD_COLUMNS).order_by(
        AccFiscalPeriod.year.desc(), AccFiscalPeriod.month.desc()
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def crud_get_fiscal_period(db: AsyncSession, period_id: int) -> dict[str, object] | None:
    stmt = select(*_PERIOD_COLUMNS).where(AccFiscalPeriod.id == period_id)
    row = (await db.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def crud_create_fiscal_period(db: AsyncSession, year: int, month: int) -> int:
    """Insert an open period. Raises IntegrityError on a duplicate (year, month)."""
    period = AccFiscalPeriod(year=year, month=month)
    db.add(period)
    await db.flush()
    return int(period.id)


async def crud_set_period_status(
    db: AsyncSession,
    period_id: int,
    new_status: str,
    *,
    closed_by_user_id: int | None = None,
    closing_entry_id: int | None = None,
) -> bool:
    """Set a period's status. When closing, stamps closed_at/closed_by and links
    the closing entry; when reopening, clears all three."""
    from datetime import datetime

    values: dict[str, object | None]
    if new_status == PERIOD_STATUS_CLOSED:
        values = {
            "status": new_status,
            "closed_at": datetime.now(UTC),
            "closed_by_user_id": closed_by_user_id,
            "closing_entry_id": closing_entry_id,
        }
    else:
        values = {
            "status": new_status,
            "closed_at": None,
            "closed_by_user_id": None,
            "closing_entry_id": None,
        }
    result = await db.execute(
        update(AccFiscalPeriod).where(AccFiscalPeriod.id == period_id).values(**values)
    )
    return bool(result.rowcount)


async def crud_is_date_in_closed_period(db: AsyncSession, d: date) -> bool:
    """True if ``d`` falls inside a closed period — either the annual period
    (month=0) or the matching monthly period for that calendar year."""
    stmt = (
        select(AccFiscalPeriod.id)
        .where(
            AccFiscalPeriod.year == d.year,
            AccFiscalPeriod.month.in_([0, d.month]),
            AccFiscalPeriod.status == PERIOD_STATUS_CLOSED,
        )
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None
