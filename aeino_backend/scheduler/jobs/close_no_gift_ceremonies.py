"""Scheduler job: auto-close published ceremonies that never took a single gift.

ADR 0040, sibling of ADR 0028's gift-acceptance window. That window only opens
on a ceremony's FIRST gateway-verified gift (`first_gift_paid_at`), so a
ceremony that publishes and never receives one has no `gifts_close_at`
deadline and would otherwise sit `published` forever — cluttering the host's
list and the admin panel, and staying reachable by a guest with an old link
indefinitely.

This job is deliberately independent of `close_expired_gift_windows.py`
rather than a branch inside it: its predicate (`first_gift_paid_at IS NULL`)
and that job's (`gifts_close_at <= now`, which only rows with a first gift
ever populate) are mutually exclusive by construction, so a ceremony can only
ever be closed by one of the two, and neither needs to know the other exists.

Idempotent: the WHERE clause only matches `published` rows with no gift ever
paid, so a re-run after a partial failure is safe, and a ceremony already
closed — by its host, or by the gift-window job — is never touched.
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
    CEREMONY_CLOSED_REASON_NO_GIFT,
    CEREMONY_STATUS_CLOSED,
    CEREMONY_STATUS_PUBLISHED,
    Ceremony,
)

logger = logging.getLogger(__name__)

SETTING_TTL_HOURS = "ceremony.no_gift_auto_close_hours"

# Fallback used only when the settings table has not been seeded yet (fresh
# test DB, migration mid-flight). The seeded value in
# `operations/admin/system_setting/service.py` is the real default and must
# stay in sync with this.
DEFAULT_TTL_HOURS = 24 * 7  # one week

# `0` switches the feature off — same convention as `ceremony.gift_window_hours`.
TTL_DISABLED = 0

# Batch cap — the next tick picks up any overflow.
_BATCH_LIMIT = 500


async def _read_ttl_hours(db: AsyncSession) -> int:
    try:
        row = await crud_get_setting(db, SETTING_TTL_HOURS)
        if row is None:
            return DEFAULT_TTL_HOURS
        v = row["value"]
        hours = int(v) if isinstance(v, int) else int(str(v))
    except Exception as err:
        logger.debug("no_gift_auto_close_hours setting fallback (%s)", err)
        return DEFAULT_TTL_HOURS
    # A negative value would close every published, gift-less ceremony on the
    # very next tick. Treat it as "off" rather than letting a typo in the
    # admin panel become a mass-close incident.
    return hours if hours > 0 else TTL_DISABLED


async def run_once() -> int:
    """Single pass — returns the number of ceremonies auto-closed."""
    async with AsyncSessionLocal() as session:
        try:
            ttl_hours = await _read_ttl_hours(session)
            if ttl_hours == TTL_DISABLED:
                return 0
            cutoff = datetime.now(UTC) - timedelta(hours=ttl_hours)

            due_stmt = (
                select(Ceremony.id)
                .where(Ceremony.status == CEREMONY_STATUS_PUBLISHED)
                .where(Ceremony.first_gift_paid_at.is_(None))
                .where(Ceremony.published_at < cutoff)
                .order_by(Ceremony.id)
                .limit(_BATCH_LIMIT)
            )
            due_ids = [int(r) for r in (await session.execute(due_stmt)).scalars().all()]
            if not due_ids:
                return 0

            now = datetime.now(UTC)
            # Re-assert `status == published AND first_gift_paid_at IS NULL` in
            # the UPDATE, and read back via RETURNING rather than trusting the
            # SELECT above: between the two, a guest may have paid the first
            # gift (which opens ADR 0028's window and takes this ceremony out
            # of this job's business), or the host may have closed it
            # themselves — either must win, and RETURNING is how we know which
            # ids actually got closed so the audit trail never lies about it.
            result = await session.execute(
                update(Ceremony)
                .where(Ceremony.id.in_(due_ids))
                .where(Ceremony.status == CEREMONY_STATUS_PUBLISHED)
                .where(Ceremony.first_gift_paid_at.is_(None))
                .values(
                    status=CEREMONY_STATUS_CLOSED,
                    closed_at=now,
                    closed_reason=CEREMONY_CLOSED_REASON_NO_GIFT,
                )
                .returning(Ceremony.id, Ceremony.host_user_id, Ceremony.published_at)
            )
            closed = result.mappings().all()
            if not closed:
                await session.rollback()
                return 0
            await session.commit()

            for row in closed:
                logger.info(
                    "ceremony_no_gift_closed id=%s host_user_id=%s published_at=%s ttl_hours=%s",
                    row["id"],
                    row["host_user_id"],
                    row["published_at"],
                    ttl_hours,
                )
                await record_admin_action(
                    actor_user_id=None,
                    actor_role="system.scheduler",
                    action="ceremony.closed_no_gift_received",
                    resource_type="ceremony",
                    resource_id=int(row["id"]),
                    request_method="JOB",
                    request_path="scheduler/close_no_gift_ceremonies",
                    ip_address="0.0.0.0",
                    metadata={
                        "host_user_id": int(row["host_user_id"]),
                        "ttl_hours": ttl_hours,
                        "published_at": row["published_at"].isoformat()
                        if row["published_at"] is not None
                        else None,
                    },
                )
            return len(closed)
        except Exception as err:
            await session.rollback()
            logger.exception("close_no_gift_ceremonies failed: %s", err)
            return 0


__all__ = ["run_once"]
