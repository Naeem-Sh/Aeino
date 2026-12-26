"""Database access layer for the settlement module.

Per project rules: no return type hints on CRUD functions.
"""

from collections.abc import Mapping, Sequence

from sqlalchemy import and_, exists, func, not_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from operations.gift.models import Gift
from operations.gift.predicates import gift_is_gateway_backed, gift_is_gateway_paid

from .models import Settlement, SettlementItem

# Namespace (classid) for host-level settlement advisory locks. The two-int
# form pg_advisory_xact_lock(classid, host_user_id) lives in a distinct lock
# space from the single-bigint lock used by the payment-callback path, so the
# two never collide.
_SETTLEMENT_LOCK_CLASSID = 4271


async def crud_lock_host_for_settlement(db: AsyncSession, host_user_id: int) -> None:
    """Serialise ALL settlement creation for one host (per-ceremony + wallet paths).

    Acquires a transaction-scoped Postgres advisory lock that is released
    automatically at COMMIT/ROLLBACK. Must be called BEFORE the
    pending-settlement / unsettled-gift reads so the check-then-insert is
    race-free under READ COMMITTED — a concurrent request blocks here until the
    first one commits, then sees the freshly-committed settlement and is rejected.
    """
    await db.execute(
        text("SELECT pg_advisory_xact_lock(:classid, :host)").bindparams(
            classid=_SETTLEMENT_LOCK_CLASSID, host=host_user_id
        )
    )


# ─────────────────────────── balance calculation ─────────────────────────────


async def crud_get_balance(db: AsyncSession, *, ceremony_id: int, host_user_id: int):
    """Compute available withdrawal balance for a ceremony.

    Returns a dict with:
      total_paid_amount     — SUM(gift.amount) for gateway-paid gifts in ceremony
                              (host-recorded cash gifts are records, never balance)
      already_settled_amount — SUM(si.amount) in non-failed settlements
      available_amount       — total_paid - already_settled (floor 0)
      pending_settlement_id  — id of an active requested|processing settlement, or None
    """
    # 1. Total paid gifts (net to host, commission excluded).
    paid_stmt = select(func.coalesce(func.sum(Gift.amount), 0)).where(
        and_(Gift.ceremony_id == ceremony_id, gift_is_gateway_paid())
    )
    total_paid = int((await db.execute(paid_stmt)).scalar_one())

    # 2. Amount already locked in active (non-failed) settlements.
    settled_stmt = (
        select(func.coalesce(func.sum(SettlementItem.amount), 0))
        .join(Settlement, SettlementItem.settlement_id == Settlement.id)
        .where(
            and_(
                Settlement.ceremony_id == ceremony_id,
                Settlement.status != "failed",
            )
        )
    )
    already_settled = int((await db.execute(settled_stmt)).scalar_one())

    # 3. Pending settlement id (at most one should exist at a time).
    pending_stmt = (
        select(Settlement.id)
        .where(
            and_(
                Settlement.ceremony_id == ceremony_id,
                Settlement.host_user_id == host_user_id,
                Settlement.status.in_(["requested", "processing"]),
            )
        )
        .limit(1)
    )
    pending_row = (await db.execute(pending_stmt)).first()
    pending_id: int | None = int(pending_row[0]) if pending_row else None

    available = max(0, total_paid - already_settled)
    return {
        "total_paid_amount": total_paid,
        "already_settled_amount": already_settled,
        "available_amount": available,
        "pending_settlement_id": pending_id,
    }


# ────────────────────────── unsettled gift lookup ────────────────────────────


async def crud_get_unsettled_paid_gifts(db: AsyncSession, *, ceremony_id: int):
    """Return gateway-paid gifts for a ceremony not yet claimed by a non-failed settlement."""
    settled_exists = exists(
        select(SettlementItem.id)
        .join(Settlement, SettlementItem.settlement_id == Settlement.id)
        .where(
            and_(
                SettlementItem.gift_id == Gift.id,
                Settlement.status != "failed",
            )
        )
    )
    stmt = select(Gift.id, Gift.amount).where(
        and_(
            Gift.ceremony_id == ceremony_id,
            gift_is_gateway_paid(),
            not_(settled_exists),
        )
    )
    result = await db.execute(stmt)
    return result.mappings().all()


async def crud_get_all_unsettled_paid_gifts(db: AsyncSession, *, host_user_id: int):
    """Return ALL gateway-paid host gifts not yet in a non-failed settlement.

    Used by wallet-level withdrawal (ceremony_id=NULL settlements).
    """
    from operations.ceremony.models import Ceremony

    settled_exists = exists(
        select(SettlementItem.id)
        .join(Settlement, SettlementItem.settlement_id == Settlement.id)
        .where(
            and_(
                SettlementItem.gift_id == Gift.id,
                Settlement.status != "failed",
            )
        )
    )
    stmt = (
        select(Gift.id, Gift.amount)
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .where(
            and_(
                Ceremony.host_user_id == host_user_id,
                gift_is_gateway_paid(),
                not_(settled_exists),
            )
        )
    )
    result = await db.execute(stmt)
    return result.mappings().all()


async def crud_gift_in_active_settlement(db: AsyncSession, *, gift_id: int) -> bool:
    """True if a gift already belongs to a non-failed (requested|processing|paid)
    settlement — i.e. its money is in-flight or already paid out to the host.

    Used by the refund path: refunding such a gift would pay the guest back while
    the host keeps (or is about to receive) the same money.
    """
    stmt = (
        select(SettlementItem.id)
        .join(Settlement, SettlementItem.settlement_id == Settlement.id)
        .where(
            and_(
                SettlementItem.gift_id == gift_id,
                Settlement.status != "failed",
            )
        )
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


async def crud_settlement_has_overlapping_gifts(db: AsyncSession, *, settlement_id: int) -> bool:
    """True if any gift in this settlement also belongs to a DIFFERENT non-failed
    settlement — a double-claim that must block payout.

    Backstop for the admin mark-paid step in case two overlapping settlements
    were ever created (e.g. a pre-advisory-lock record).
    """
    si_self = aliased(SettlementItem)
    si_other = aliased(SettlementItem)
    stmt = (
        select(si_self.gift_id)
        .join(si_other, si_other.gift_id == si_self.gift_id)
        .join(Settlement, si_other.settlement_id == Settlement.id)
        .where(
            and_(
                si_self.settlement_id == settlement_id,
                si_other.settlement_id != settlement_id,
                Settlement.status != "failed",
            )
        )
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


async def crud_settlement_has_non_gateway_gifts(db: AsyncSession, *, settlement_id: int) -> bool:
    """True if any gift in this settlement has no payment transaction — a
    host-recorded cash gift whose money never reached Aeino.

    Backstop for the admin mark-paid step: settlements requested before cash
    gifts were excluded from collection may still carry one.
    """
    stmt = (
        select(SettlementItem.id)
        .join(Gift, SettlementItem.gift_id == Gift.id)
        .where(
            and_(
                SettlementItem.settlement_id == settlement_id,
                not_(gift_is_gateway_backed()),
            )
        )
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


async def crud_has_pending_wallet_settlement(db: AsyncSession, *, host_user_id: int) -> bool:
    """True if host has an active wallet-level settlement (ceremony_id IS NULL, not failed)."""
    stmt = (
        select(Settlement.id)
        .where(
            and_(
                Settlement.host_user_id == host_user_id,
                Settlement.ceremony_id.is_(None),
                Settlement.status.in_(["requested", "processing"]),
            )
        )
        .limit(1)
    )
    row = (await db.execute(stmt)).first()
    return row is not None


# ─────────────────────────────── write ops ───────────────────────────────────


async def crud_create_settlement(db: AsyncSession, data: dict[str, object]):
    obj = Settlement(**data)
    db.add(obj)
    await db.flush()
    return obj.id


async def crud_create_settlement_items(
    db: AsyncSession, settlement_id: int, gift_items: Sequence[Mapping[str, object]]
) -> None:
    items = [
        SettlementItem(
            settlement_id=settlement_id,
            gift_id=int(row["id"]),  # type: ignore[call-overload]  # RowMapping int
            amount=int(row["amount"]),  # type: ignore[call-overload]  # RowMapping int
        )
        for row in gift_items
    ]
    db.add_all(items)
    await db.flush()


# ────────────────────────────── read ops ─────────────────────────────────────


async def crud_list_settlements(
    db: AsyncSession,
    *,
    host_user_id: int,
    ceremony_id: int | None,
    page: int,
    page_size: int,
) -> tuple[list, int]:
    base_filters = [Settlement.host_user_id == host_user_id]
    if ceremony_id is not None:
        base_filters.append(Settlement.ceremony_id == ceremony_id)
    total = int(
        (await db.execute(select(func.count(Settlement.id)).where(*base_filters))).scalar_one()
    )
    stmt = (
        select(
            Settlement.id,
            Settlement.ceremony_id,
            Settlement.host_user_id,
            Settlement.status,
            Settlement.amount,
            Settlement.iban_snapshot,
            Settlement.bank_account_name_snapshot,
            Settlement.created_at,
            Settlement.paid_at,
            Settlement.failed_at,
            Settlement.failure_reason,
        )
        .where(*base_filters)
        .order_by(Settlement.created_at.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    result = await db.execute(stmt)
    return list(result.mappings().all()), total


async def crud_get_settlement_by_id(db: AsyncSession, settlement_id: int):
    item_count_subq = (
        select(func.count(SettlementItem.id))
        .where(SettlementItem.settlement_id == settlement_id)
        .scalar_subquery()
    )
    stmt = select(
        Settlement.id,
        Settlement.ceremony_id,
        Settlement.host_user_id,
        Settlement.status,
        Settlement.amount,
        Settlement.iban_snapshot,
        Settlement.bank_account_name_snapshot,
        Settlement.created_at,
        Settlement.processed_at,
        Settlement.paid_at,
        Settlement.failed_at,
        Settlement.failure_reason,
        Settlement.admin_note,
        item_count_subq.label("item_count"),
    ).where(Settlement.id == settlement_id)
    result = await db.execute(stmt)
    return result.mappings().first()
