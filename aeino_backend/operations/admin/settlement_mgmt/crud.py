"""CRUD layer for admin settlement management."""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from operations.auth.models import User
from operations.ceremony.models import Ceremony, CeremonyType
from operations.ceremony.naming import ceremony_display_name_expr
from operations.settlement.models import Settlement, SettlementItem


async def crud_list_settlements_admin(
    db: AsyncSession, status: str | None, page: int, page_size: int
) -> tuple[list[dict[str, object]], int]:
    item_count_sq = (
        select(func.count(SettlementItem.id))
        .where(SettlementItem.settlement_id == Settlement.id)
        .scalar_subquery()
    )

    base_stmt = (
        select(
            Settlement.id,
            Settlement.host_user_id,
            User.full_name.label("host_name"),
            User.phone.label("host_phone"),
            Settlement.ceremony_id,
            ceremony_display_name_expr().label("ceremony_title"),
            Settlement.status,
            Settlement.amount,
            Settlement.iban_snapshot,
            Settlement.created_at,
            Settlement.paid_at,
            Settlement.failed_at,
            Settlement.failure_reason,
            Settlement.admin_note,
            item_count_sq.label("item_count"),
        )
        .join(User, User.id == Settlement.host_user_id)
        # OUTER: wallet-level withdrawals have ceremony_id = NULL and must
        # still appear in the admin queue — an inner join silently hides them.
        .join(Ceremony, Ceremony.id == Settlement.ceremony_id, isouter=True)
        .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id, isouter=True)
    )

    count_stmt = select(func.count()).select_from(Settlement)

    if status:
        base_stmt = base_stmt.where(Settlement.status == status)
        count_stmt = count_stmt.where(Settlement.status == status)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        (
            await db.execute(
                base_stmt.order_by(Settlement.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .mappings()
        .all()
    )

    return [dict(r) for r in rows], total


async def crud_get_settlement_detail(
    db: AsyncSession, settlement_id: int
) -> dict[str, object] | None:
    item_count_sq = (
        select(func.count(SettlementItem.id))
        .where(SettlementItem.settlement_id == Settlement.id)
        .scalar_subquery()
    )

    row = (
        (
            await db.execute(
                select(
                    Settlement.id,
                    Settlement.host_user_id,
                    User.full_name.label("host_name"),
                    User.phone.label("host_phone"),
                    Settlement.ceremony_id,
                    ceremony_display_name_expr().label("ceremony_title"),
                    Settlement.status,
                    Settlement.amount,
                    Settlement.iban_snapshot,
                    Settlement.bank_account_name_snapshot,
                    Settlement.processed_at,
                    Settlement.created_at,
                    Settlement.paid_at,
                    Settlement.failed_at,
                    Settlement.failure_reason,
                    Settlement.admin_note,
                    item_count_sq.label("item_count"),
                )
                .join(User, User.id == Settlement.host_user_id)
                .join(Ceremony, Ceremony.id == Settlement.ceremony_id, isouter=True)
                .join(CeremonyType, Ceremony.ceremony_type_id == CeremonyType.id, isouter=True)
                .where(Settlement.id == settlement_id)
            )
        )
        .mappings()
        .first()
    )

    if not row:
        return None

    d = dict(row)

    items = (
        (
            await db.execute(
                select(
                    SettlementItem.id,
                    SettlementItem.gift_id,
                    SettlementItem.amount,
                    SettlementItem.created_at,
                ).where(SettlementItem.settlement_id == settlement_id)
            )
        )
        .mappings()
        .all()
    )

    d["items"] = [dict(i) for i in items]
    return d


async def crud_get_settlement_status(db: AsyncSession, settlement_id: int) -> str | None:
    return (
        await db.execute(select(Settlement.status).where(Settlement.id == settlement_id))
    ).scalar_one_or_none()


async def crud_update_settlement_status(
    db: AsyncSession, settlement_id: int, status: str, extra_fields: dict[str, object]
) -> bool:
    values = {"status": status, **extra_fields}
    res = await db.execute(
        update(Settlement).where(Settlement.id == settlement_id).values(**values)
    )
    return bool(res.rowcount)
