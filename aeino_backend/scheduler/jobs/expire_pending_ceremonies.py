"""Scheduler job: flip stale ``pending_payment`` ceremonies to ``expired``.

A ceremony lands in ``pending_payment`` after step 2 of the wizard and
stays there until the setup-fee payment verifies (→ ``published``). If
the host never completes step 3, or the gateway round-trip never returns,
the row would sit forever — blocking future ``CEREMONY_DUPLICATE_*``
uniqueness checks and cluttering the host's list.

This job runs periodically (default every hour, see ``runner.py``):

1. Read the configured TTL from ``SYSTEM_SETTING.ceremony.pending_payment_ttl_hours``.
2. Find ceremonies in ``pending_payment`` older than the cutoff.
3. Flip them to ``expired`` in one bulk UPDATE.
4. Emit one structured log line + one audit event per expiration so the
   admin panel surfaces them.

Idempotent: re-running the job after a partial failure is safe (the
WHERE clause excludes already-expired rows).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database import AsyncSessionLocal
from operations.admin.audit.writer import record_admin_action
from operations.admin.system_setting.crud import crud_get_setting
from operations.ceremony.models import (
    CEREMONY_STATUS_EXPIRED,
    CEREMONY_STATUS_PENDING_PAYMENT,
    Ceremony,
)

logger = logging.getLogger(__name__)

_DEFAULT_TTL_HOURS = 48


async def _read_ttl_hours(db: AsyncSession) -> int:
    try:
        row = await crud_get_setting(db, "ceremony.pending_payment_ttl_hours")
        if row is None:
            return _DEFAULT_TTL_HOURS
        v = row["value"]
        return int(v) if isinstance(v, int) else int(str(v))
    except Exception as err:
        logger.debug("ttl_hours setting fallback (%s)", err)
        return _DEFAULT_TTL_HOURS


async def run_once() -> int:
    """Single pass — returns the number of ceremonies flipped to expired."""
    async with AsyncSessionLocal() as session:
        try:
            ttl_hours = await _read_ttl_hours(session)
            cutoff = datetime.now(UTC) - timedelta(hours=ttl_hours)

            # Find stale rows first so we can audit each one by id. Bulk
            # UPDATE alone would be slightly faster but loses traceability.
            stale_stmt = (
                select(Ceremony.id, Ceremony.host_user_id, Ceremony.created_at)
                .where(Ceremony.status == CEREMONY_STATUS_PENDING_PAYMENT)
                .where(Ceremony.created_at < cutoff)
                .order_by(Ceremony.id)
                .limit(500)  # batch cap — next tick picks up the rest
            )
            stale = (await session.execute(stale_stmt)).mappings().all()
            if not stale:
                return 0

            ids = [int(r["id"]) for r in stale]
            await session.execute(
                update(Ceremony)
                .where(Ceremony.id.in_(ids))
                .where(Ceremony.status == CEREMONY_STATUS_PENDING_PAYMENT)
                .values(status=CEREMONY_STATUS_EXPIRED)
            )
            await session.commit()

            for row in stale:
                logger.info(
                    "ceremony_expired id=%s host_user_id=%s created_at=%s ttl_hours=%s",
                    row["id"],
                    row["host_user_id"],
                    row["created_at"],
                    ttl_hours,
                )
                await record_admin_action(
                    actor_user_id=None,
                    actor_role="system.scheduler",
                    action="ceremony.expired",
                    resource_type="ceremony",
                    resource_id=int(row["id"]),
                    request_method="JOB",
                    request_path="scheduler/expire_pending_ceremonies",
                    ip_address="0.0.0.0",
                    metadata={
                        "host_user_id": int(row["host_user_id"]),
                        "ttl_hours": ttl_hours,
                        "created_at": row["created_at"].isoformat()
                        if row["created_at"] is not None
                        else None,
                    },
                )
            return len(ids)
        except Exception as err:
            await session.rollback()
            logger.exception("expire_pending_ceremonies failed: %s", err)
            return 0


__all__ = ["run_once"]
