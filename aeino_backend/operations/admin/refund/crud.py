"""CRUD layer for admin refund management."""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import RefundRequest


async def crud_create_refund_request(db: AsyncSession, data: dict[str, object]) -> int:
    row = RefundRequest(**data)
    db.add(row)
    await db.flush()
    return int(row.id)


async def crud_get_refund_request(db: AsyncSession, refund_id: int) -> dict[str, object] | None:
    row = (
        (await db.execute(select(RefundRequest).where(RefundRequest.id == refund_id)))
        .scalars()
        .first()
    )
    if row is None:
        return None
    return {
        "id": row.id,
        "gift_id": row.gift_id,
        "amount_snapshot": row.amount_snapshot,
        "status": row.status,
        "reason": row.reason,
        "requested_by_admin_id": row.requested_by_admin_id,
        "approved_by_admin_id": row.approved_by_admin_id,
        "approved_at": row.approved_at,
        "rejected_at": row.rejected_at,
        "admin_note": row.admin_note,
        "created_at": row.created_at,
    }


async def crud_get_refund_by_gift(db: AsyncSession, gift_id: int) -> dict[str, object] | None:
    row = (
        (await db.execute(select(RefundRequest).where(RefundRequest.gift_id == gift_id)))
        .scalars()
        .first()
    )
    if row is None:
        return None
    return {
        "id": row.id,
        "status": row.status,
        "amount_snapshot": row.amount_snapshot,
    }


async def crud_get_refund_status(db: AsyncSession, refund_id: int) -> str | None:
    return (
        await db.execute(select(RefundRequest.status).where(RefundRequest.id == refund_id))
    ).scalar_one_or_none()


async def crud_update_refund_status(
    db: AsyncSession,
    refund_id: int,
    from_status: str,
    status: str,
    extra_fields: dict[str, object],
) -> bool:
    """Compare-and-set transition: only moves a row still in ``from_status``.

    Returns False when another request already moved it, so two concurrent
    approvals cannot both post the refund journal entry and side effects.
    """
    values = {"status": status, **extra_fields}
    res = await db.execute(
        update(RefundRequest)
        .where(RefundRequest.id == refund_id, RefundRequest.status == from_status)
        .values(**values)
    )
    return bool(res.rowcount)


async def crud_list_refunds_admin(
    db: AsyncSession,
    status: str | None,
    page: int,
    page_size: int,
) -> tuple[list[dict[str, object]], int]:
    base_stmt = select(
        RefundRequest.id,
        RefundRequest.gift_id,
        RefundRequest.amount_snapshot,
        RefundRequest.status,
        RefundRequest.reason,
        RefundRequest.requested_by_admin_id,
        RefundRequest.created_at,
        RefundRequest.approved_at,
        RefundRequest.rejected_at,
    )
    count_stmt = select(func.count()).select_from(RefundRequest)

    if status:
        base_stmt = base_stmt.where(RefundRequest.status == status)
        count_stmt = count_stmt.where(RefundRequest.status == status)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        (
            await db.execute(
                base_stmt.order_by(RefundRequest.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows], total
