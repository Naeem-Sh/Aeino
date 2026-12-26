"""Scheduler job: flip ceremonies whose gift window has expired to ``closed``.

ADR 0028. A ceremony's window opens on its first gateway-verified gift and
``gifts_close_at`` is frozen at that moment. This job makes the *status label*
catch up with that deadline.

Read this before changing anything here
---------------------------------------
**This job is not what stops the money.** `operations.ceremony.gift_window.
assert_ceremony_accepts_gifts` is, and it runs on every money-in request against
the clock, so a ceremony stops taking gifts at its deadline to the second
whether or not this job has run. What this job does is keep `status` honest —
for the host's list, the guest's page, the admin panel, and the settlement flow.

That separation is the whole design. If enforcement lived here instead, a
ceremony on this job's tick interval would keep accepting money for up to one
full interval past its deadline. So: this job may lag; the guard may not. Do not
"optimise" by dropping the request-time check because the scheduler covers it.

Idempotent: the WHERE clause only matches ``published`` rows, so a re-run after
a partial failure is safe, and a ceremony already closed by its host is never
touched (its ``closed_reason`` stays ``host``).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database import AsyncSessionLocal
from operations.admin.audit.writer import record_admin_action
from operations.ceremony.models import (
    CEREMONY_CLOSED_REASON_GIFT_WINDOW,
    CEREMONY_STATUS_CLOSED,
    CEREMONY_STATUS_PUBLISHED,
    Ceremony,
)

logger = logging.getLogger(__name__)

# Batch cap — the next tick picks up any overflow. Sized well above any
# plausible number of ceremonies expiring inside one tick.
_BATCH_LIMIT = 500


async def _close_batch(session: AsyncSession, now: datetime) -> list[dict[str, Any]]:
    """Select and close one batch. Returns the rows that were closed."""
    due_stmt = (
        select(
            Ceremony.id,
            Ceremony.host_user_id,
            Ceremony.first_gift_paid_at,
            Ceremony.gifts_close_at,
        )
        .where(Ceremony.status == CEREMONY_STATUS_PUBLISHED)
        .where(Ceremony.gifts_close_at.is_not(None))
        .where(Ceremony.gifts_close_at <= now)
        .order_by(Ceremony.id)
        .limit(_BATCH_LIMIT)
    )
    due = (await session.execute(due_stmt)).mappings().all()
    if not due:
        return []

    ids = [int(r["id"]) for r in due]
    # Re-assert `status == published` in the UPDATE: between the SELECT and here
    # the host may have closed one themselves, and their reason must win.
    await session.execute(
        update(Ceremony)
        .where(Ceremony.id.in_(ids))
        .where(Ceremony.status == CEREMONY_STATUS_PUBLISHED)
        .values(
            status=CEREMONY_STATUS_CLOSED,
            closed_at=now,
            closed_reason=CEREMONY_CLOSED_REASON_GIFT_WINDOW,
        )
    )
    await session.commit()
    return [dict(r) for r in due]


async def run_once() -> int:
    """Single pass — returns the number of ceremonies auto-closed."""
    async with AsyncSessionLocal() as session:
        try:
            now = datetime.now(UTC)
            closed = await _close_batch(session, now)
            if not closed:
                return 0

            for row in closed:
                first_paid = row["first_gift_paid_at"]
                close_at = row["gifts_close_at"]
                logger.info(
                    "ceremony_gift_window_closed id=%s host_user_id=%s "
                    "first_gift_paid_at=%s gifts_close_at=%s",
                    row["id"],
                    row["host_user_id"],
                    first_paid,
                    close_at,
                )
                await record_admin_action(
                    actor_user_id=None,
                    actor_role="system.scheduler",
                    action="ceremony.closed_gift_window_expired",
                    resource_type="ceremony",
                    resource_id=int(row["id"]),
                    request_method="JOB",
                    request_path="scheduler/close_expired_gift_windows",
                    ip_address="0.0.0.0",
                    metadata={
                        "host_user_id": int(row["host_user_id"]),
                        "first_gift_paid_at": first_paid.isoformat()
                        if isinstance(first_paid, datetime)
                        else None,
                        "gifts_close_at": close_at.isoformat()
                        if isinstance(close_at, datetime)
                        else None,
                    },
                )
            return len(closed)
        except Exception as err:
            await session.rollback()
            logger.exception("close_expired_gift_windows failed: %s", err)
            return 0


__all__ = ["run_once"]
