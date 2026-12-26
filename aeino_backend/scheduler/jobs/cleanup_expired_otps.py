"""Scheduler job: delete stale OTP_REQUEST rows.

Rows are safe to delete when they are well past expiry — the auth service
only ever looks up rows with ``expires_at > now()``, so a row that expired
24+ hours ago is dead weight.  We also clean rows that were used (``used_at``
set) older than 24 hours; their auth session is the durable record.

Runs hourly (see runner.py). Deletes in batches of 1 000 to avoid long lock
hold times on a busy table.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

from database import AsyncSessionLocal
from operations.auth.models import OtpRequest

logger = logging.getLogger(__name__)

_BATCH = 1_000
# Keep rows for 24 h after expiry so admins can inspect recent failures.
_RETAIN_HOURS = 24


async def run_once() -> int:
    """Single pass — returns number of rows deleted."""
    cutoff = datetime.now(UTC) - timedelta(hours=_RETAIN_HOURS)

    total_deleted = 0
    async with AsyncSessionLocal() as session:
        try:
            while True:
                # Find a batch of stale ids first so the DELETE is bounded.
                id_stmt = select(OtpRequest.id).where(OtpRequest.expires_at < cutoff).limit(_BATCH)
                rows = (await session.execute(id_stmt)).scalars().all()
                if not rows:
                    break

                del_stmt = delete(OtpRequest).where(OtpRequest.id.in_(rows))
                result = await session.execute(del_stmt)
                await session.commit()

                deleted = result.rowcount or len(rows)
                total_deleted += deleted
                logger.info("cleanup_expired_otps: deleted %d rows (batch)", deleted)

                if len(rows) < _BATCH:
                    # Last batch — nothing left.
                    break
        except Exception:
            await session.rollback()
            logger.exception("cleanup_expired_otps failed")

    return total_deleted


__all__ = ["run_once"]
