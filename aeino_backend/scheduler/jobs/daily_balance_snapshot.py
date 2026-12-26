"""Scheduler job: take a daily balance snapshot for every active ceremony.

One BalanceSnapshot row per (ceremony_id, today_utc) is inserted or replaced.
The snapshot stores:
  - total_paid_rial   — SUM of gift.amount for gateway-paid gifts (host-recorded
                        cash gifts are records, not money Aeino holds)
  - total_settled_rial — SUM of settlement amounts in non-failed settlements
  - available_rial    — total_paid - total_settled
  - gift_count        — count of gateway-paid gifts

Skips the job entirely if SYSTEM_SETTING 'balance_snapshot.enabled' is false.

Runs daily (see runner.py). Uses INSERT … ON CONFLICT DO UPDATE so re-running
on the same day is idempotent.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from database import AsyncSessionLocal
from operations.admin.system_setting.crud import crud_get_setting
from operations.ceremony.models import Ceremony
from operations.gift.models import Gift
from operations.gift.predicates import gift_is_gateway_paid
from operations.settlement.models import BalanceSnapshot, Settlement, SettlementItem

logger = logging.getLogger(__name__)


async def _is_enabled(db: AsyncSession) -> bool:
    try:
        row = await crud_get_setting(db, "balance_snapshot.enabled")
        if row is None:
            return True
        return bool(row["value"])
    except Exception as e:
        logger.warning(
            "balance_snapshot: could not read enabled setting — defaulting to enabled: %s", e
        )
        return True


async def _compute_snapshot(db: AsyncSession, ceremony_id: int, today: date) -> dict[str, object]:
    """Compute balance figures for one ceremony."""
    # Total paid gifts.
    paid_stmt = select(
        func.coalesce(func.sum(Gift.amount), 0).label("total_paid"),
        func.count(Gift.id).label("gift_count"),
    ).where(
        Gift.ceremony_id == ceremony_id,
        gift_is_gateway_paid(),
    )
    paid_row = (await db.execute(paid_stmt)).mappings().first()
    total_paid = int(paid_row["total_paid"]) if paid_row else 0
    gift_count = int(paid_row["gift_count"]) if paid_row else 0

    # Settled amounts: sum of settlement_items linked to non-failed settlements.
    settled_stmt = (
        select(func.coalesce(func.sum(SettlementItem.amount), 0).label("total_settled"))
        .join(Settlement, SettlementItem.settlement_id == Settlement.id)
        .join(Gift, SettlementItem.gift_id == Gift.id)
        .where(
            Gift.ceremony_id == ceremony_id,
            Settlement.status.notin_(["failed"]),
        )
    )
    settled_row = (await db.execute(settled_stmt)).mappings().first()
    total_settled = int(settled_row["total_settled"]) if settled_row else 0

    return {
        "ceremony_id": ceremony_id,
        "snapshot_date": today,
        "total_paid_rial": total_paid,
        "total_settled_rial": total_settled,
        "available_rial": max(0, total_paid - total_settled),
        "gift_count": gift_count,
        "created_at": datetime.now(UTC),
    }


async def run_once() -> int:
    """Single pass — returns number of ceremonies snapshotted."""
    today = datetime.now(UTC).date()
    snapshotted = 0

    async with AsyncSessionLocal() as session:
        try:
            if not await _is_enabled(session):
                logger.info("daily_balance_snapshot: disabled via SYSTEM_SETTING — skipping")
                return 0

            # Fetch active ceremony ids.
            ceremony_ids_stmt = (
                select(Ceremony.id)
                .where(Ceremony.status.in_(["published", "closed"]))
                .order_by(Ceremony.id)
            )
            ceremony_ids = (await session.execute(ceremony_ids_stmt)).scalars().all()

            for ceremony_id in ceremony_ids:
                data = await _compute_snapshot(session, int(ceremony_id), today)

                stmt = pg_insert(BalanceSnapshot).values(**data)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_balance_snapshot_ceremony_date",
                    set_={
                        "total_paid_rial": stmt.excluded.total_paid_rial,
                        "total_settled_rial": stmt.excluded.total_settled_rial,
                        "available_rial": stmt.excluded.available_rial,
                        "gift_count": stmt.excluded.gift_count,
                        "created_at": stmt.excluded.created_at,
                    },
                )
                await session.execute(stmt)
                snapshotted += 1

            await session.commit()
            logger.info(
                "daily_balance_snapshot: snapshotted %d ceremonies for %s",
                snapshotted,
                today,
            )
        except Exception:
            await session.rollback()
            logger.exception("daily_balance_snapshot failed")

    return snapshotted


__all__ = ["run_once"]
