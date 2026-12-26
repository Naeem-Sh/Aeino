"""Scheduler job: retry SMS notifications that previously failed.

Picks up Notification rows where:
  - trigger_code is NOT 'invitation.guest' (that one has its own job)
  - status = 'failed'
  - next_retry_at <= now()     (backoff window has elapsed)
  - attempts < max_retry       (not yet exhausted)

For each row:
  1. Re-send via NotificationClient.send_text()
  2. On success  → mark status='sent'
  3. On failure  → call crud_mark_notification_failed() which recomputes
                   next_retry_at or promotes to dead_letter when attempts
                   hit the configured max.

Configuration (SYSTEM_SETTING):
  notification.max_retry_attempts      default 3
  notification.retry_backoff_base_seconds  default 300

Runs every 5 minutes (see runner.py). Processes up to 50 rows per pass
to keep each run short.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import AsyncSessionLocal
from operations.admin.system_setting.crud import crud_get_setting
from operations.notification.client import NotificationClient
from operations.notification.crud import (
    crud_mark_notification_failed,
    crud_mark_notification_sent,
)
from operations.notification.models import (
    NOTIFICATION_STATUS_FAILED,
    Notification,
)
from operations.notification.templates import TRIGGER_INVITATION_GUEST

logger = logging.getLogger(__name__)

_BATCH = 50
_DEFAULT_MAX_RETRY = 3
_DEFAULT_BACKOFF_BASE = 300


async def _read_config(db: AsyncSession) -> tuple[int, int]:
    """Return (max_retry, backoff_base_seconds) from SYSTEM_SETTING."""
    try:
        max_row = await crud_get_setting(db, "notification.max_retry_attempts")
        backoff_row = await crud_get_setting(db, "notification.retry_backoff_base_seconds")
        max_retry = int(max_row["value"]) if max_row else _DEFAULT_MAX_RETRY  # type: ignore[call-overload]
        backoff = int(backoff_row["value"]) if backoff_row else _DEFAULT_BACKOFF_BASE  # type: ignore[call-overload]
        return max_retry, backoff
    except Exception:
        return _DEFAULT_MAX_RETRY, _DEFAULT_BACKOFF_BASE


async def run_once() -> int:
    """Single pass — returns the number of notifications retried."""
    now = datetime.now(UTC)
    retried = 0
    client = NotificationClient()

    async with AsyncSessionLocal() as session:
        try:
            max_retry, backoff_base = await _read_config(session)

            stmt = (
                select(
                    Notification.id,
                    Notification.recipient_phone,
                    Notification.body,
                    Notification.attempts,
                )
                .where(Notification.status == NOTIFICATION_STATUS_FAILED)
                .where(Notification.next_retry_at <= now)
                .where(Notification.attempts < max_retry)
                # Guest invitations retry through `dispatch_invitations`, which
                # consumes a purchased credit per attempt. Retrying one here
                # would send a message the host never paid for (ADR 0035 §9).
                .where(Notification.trigger_code != TRIGGER_INVITATION_GUEST)
                .order_by(Notification.next_retry_at)
                .limit(_BATCH)
            )
            rows = (await session.execute(stmt)).mappings().all()

            for row in rows:
                nid = int(row["id"])
                phone = str(row["recipient_phone"])
                body = str(row["body"])
                attempts = int(row["attempts"])

                try:
                    provider_ref = await client.send_text(phone=phone, body=body)
                    await crud_mark_notification_sent(session, nid, provider_ref)
                    logger.info(
                        "notification_retry ok id=%s phone=%s attempts=%s",
                        nid,
                        phone[:6] + "***",
                        attempts,
                    )
                except Exception as err:
                    await crud_mark_notification_failed(
                        session,
                        nid,
                        str(err),
                        current_attempts=attempts,
                        max_attempts=max_retry,
                        backoff_base_seconds=backoff_base,
                    )
                    logger.warning(
                        "notification_retry failed id=%s attempts=%s err=%s",
                        nid,
                        attempts + 1,
                        err,
                    )

                retried += 1

            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("retry_failed_notifications job crashed")

    return retried


__all__ = ["run_once"]
