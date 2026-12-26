"""Database access layer for the wallet module.

No return type hints per project conventions.
All amounts in Rials (BigInteger, never floats).
"""

from sqlalchemy import and_, exists, func, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr
from operations.gift.models import Gift
from operations.gift.predicates import gift_is_gateway_paid
from operations.settlement.models import Settlement, SettlementItem


async def crud_get_wallet_balance(db: AsyncSession, *, user_id: int):
    """Cross-ceremony balance for a host.

    Returns:
        total_received_rial     — SUM(gift.amount WHERE gateway-paid, all host ceremonies); lifetime
        total_withdrawn_rial    — SUM(settlement.amount WHERE paid); lifetime money that left
        pending_withdrawal_rial — SUM(settlement.amount WHERE requested|processing); in-flight
        balance_rial            — SUM(unsettled paid gifts); actually available to withdraw

    The available balance is the sum of paid gifts NOT yet tied to a non-failed
    settlement. This is the SAME predicate the withdrawal collection uses, so the
    moment a host requests a withdrawal (gifts get settlement_items on a
    requested settlement) the available balance drops, and when an admin marks
    the settlement failed the gifts are released and the balance returns —
    automatically, with no separate bookkeeping.

    gift.amount is the net-to-host amount (commission already excluded in the
    Gift model; commission_amount is tracked separately for reporting).

    Host-recorded cash gifts never count: their money never reached Aeino
    (see operations/gift/predicates.py).
    """
    received_stmt = (
        select(func.coalesce(func.sum(Gift.amount), 0))
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .where(
            and_(
                Ceremony.host_user_id == user_id,
                gift_is_gateway_paid(),
            )
        )
    )
    total_received = int((await db.execute(received_stmt)).scalar_one())

    withdrawn_stmt = select(func.coalesce(func.sum(Settlement.amount), 0)).where(
        and_(
            Settlement.host_user_id == user_id,
            Settlement.status == "paid",
        )
    )
    total_withdrawn = int((await db.execute(withdrawn_stmt)).scalar_one())

    pending_stmt = select(func.coalesce(func.sum(Settlement.amount), 0)).where(
        and_(
            Settlement.host_user_id == user_id,
            Settlement.status.in_(["requested", "processing"]),
        )
    )
    pending_withdrawal = int((await db.execute(pending_stmt)).scalar_one())

    # Available = paid gifts not locked into a non-failed settlement.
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
    available_stmt = (
        select(func.coalesce(func.sum(Gift.amount), 0))
        .join(Ceremony, Gift.ceremony_id == Ceremony.id)
        .where(
            and_(
                Ceremony.host_user_id == user_id,
                gift_is_gateway_paid(),
                not_(settled_exists),
            )
        )
    )
    available = int((await db.execute(available_stmt)).scalar_one())

    return {
        "total_received_rial": total_received,
        "total_withdrawn_rial": total_withdrawn,
        "pending_withdrawal_rial": pending_withdrawal,
        "balance_rial": max(0, available),
    }


async def crud_list_ceremony_collections(db: AsyncSession, *, user_id: int):
    """Aggregate gateway-paid gifts per ceremony for the wallet transaction ledger.

    Returns one row per ceremony that has at least one gateway-paid gift; cash
    gifts are left out so the ledger reconciles against withdrawals.
    Ordered by ceremony.event_date descending so the most recent ceremonies
    appear first before the merge with withdrawals.
    """
    stmt = (
        select(
            Ceremony.id.label("ceremony_id"),
            ceremony_display_name_expr().label("ceremony_title"),
            Ceremony.slug.label("ceremony_slug"),
            Ceremony.event_date.label("date"),
            func.sum(Gift.amount).label("amount_rial"),
        )
        .join(Gift, Gift.ceremony_id == Ceremony.id)
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id)
        .where(
            and_(
                Ceremony.host_user_id == user_id,
                gift_is_gateway_paid(),
            )
        )
        # The display name is derived, so every column it reads has to be
        # grouped on — not the single stored column this used to group by.
        .group_by(
            Ceremony.id,
            CeremonyType.name_fa,
            Ceremony.beneficiary_primary_name,
            Ceremony.beneficiary_secondary_name,
            Ceremony.slug,
            Ceremony.event_date,
        )
        .order_by(Ceremony.event_date.desc())
    )
    result = await db.execute(stmt)
    return result.mappings().all()


async def crud_list_settlement_withdrawals(db: AsyncSession, *, user_id: int):
    """List all settlement withdrawal requests for a host.

    Includes all statuses (requested / processing / paid / failed) so the host
    can see in-progress and failed withdrawals in the ledger, not just paid ones.
    Ordered by created_at descending.
    """
    stmt = (
        select(
            Settlement.id.label("settlement_id"),
            Settlement.amount.label("amount_rial"),
            Settlement.status.label("settlement_status"),
            Settlement.failure_reason.label("failure_reason"),
            Settlement.created_at.label("date"),
        )
        .where(Settlement.host_user_id == user_id)
        .order_by(Settlement.created_at.desc())
    )
    result = await db.execute(stmt)
    return result.mappings().all()
